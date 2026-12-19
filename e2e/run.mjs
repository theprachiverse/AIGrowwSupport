// Full-stack end-to-end check: real API + worker + Next.js server + a real Chrome, real Groq/Gemini calls, MCP in MOCK mode
// (nothing is written to Google). Everything happens in logs/e2e/ (git-ignored); your own database is never touched.
//
//   node e2e/run.mjs            # build the frontend, start everything, run the checks, tear down
//   node e2e/run.mjs --no-build # reuse the existing frontend build (it must have been built by this script)
//   E2E_DATABASE_URL=postgresql+psycopg://user@host:port/db node e2e/run.mjs   # run on PostgreSQL (needs the pgvector extension)
//                                                                              # instead of the throw-away SQLite file; the schema in it is DROPPED first
//
// Needs: uv, node, Chrome (or Edge) installed, LLM keys in .env, data/prod_index, data/incoming/reviews-*.csv.
// Exit code 0 = every HARD check passed. SOFT checks (LLM-dependent outcomes) are reported but do not fail the run.
import { spawn, spawnSync, execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { chromium } from 'playwright-core';

const ROOT = path.resolve(import.meta.dirname, '..');
const OUT = path.join(ROOT, 'logs', 'e2e');
const API_PORT = 8011, WEB_PORT = 3011;
const API = `http://127.0.0.1:${API_PORT}`, WEB = `http://localhost:${WEB_PORT}`;
const DB = path.join(OUT, 'e2e.db');
const NO_BUILD = process.argv.includes('--no-build');
const WEEK = { iso_year: 2026, iso_week: 48 };

fs.mkdirSync(OUT, { recursive: true });
for (const f of fs.readdirSync(OUT)) if (/^e2e\.db/.test(f)) fs.rmSync(path.join(OUT, f), { force: true });

const results = [];
const check = (name, ok, detail = '', hard = true) => {
  results.push({ name, ok: !!ok, detail: String(detail ?? ''), hard });
  console.log(`${ok ? 'PASS' : hard ? 'FAIL' : 'WARN'}  ${name}${detail ? '  :: ' + String(detail).slice(0, 220) : ''}`);
  return !!ok;
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const procs = [];

const baseEnv = {
  ...process.env,
  APP_ENV: 'dev',
  DATABASE_URL: process.env.E2E_DATABASE_URL || `sqlite:///${DB.replace(/\\/g, '/')}`,
  LOCAL_DEV_USER: 'e2e@example.com',
  LOCAL_DEV_ROLE: 'approver',
  MCP_MODE: 'mock',
  GDOC_PULSE_DOC_ID: '',
  GMAIL_PULSE_TO: '["e2e@example.com"]',
  GMAIL_SEND_ENABLED: 'false',
  FRONTEND_ORIGIN: WEB,
  PYTHONUNBUFFERED: '1',
};
// E2E_LITE=1: the small-host configuration (one process: API + worker thread, no reranker): what a 512 MB free host runs.
const LITE = process.env.E2E_LITE === '1';
if (LITE) Object.assign(baseEnv, { RERANK: 'off', RUN_WORKER_IN_API: 'true' });
const uvRun = (args, opts = {}) => spawnSync('uv', ['run', ...args], { cwd: path.join(ROOT, 'backend'), env: baseEnv, encoding: 'utf8', ...opts });
function start(name, cmd, args, { cwd, env }) {
  const log = fs.openSync(path.join(OUT, `${name}.log`), 'w');
  const p = spawn(cmd, args, { cwd, env, stdio: ['ignore', log, log], shell: process.platform === 'win32' && cmd !== 'uv' });
  procs.push({ name, p });
  return p;
}
function killAll() {
  for (const { p } of procs) {
    try { if (process.platform === 'win32') execFileSync('taskkill', ['/pid', String(p.pid), '/T', '/F'], { stdio: 'ignore' }); else p.kill('SIGTERM'); } catch {}
  }
}
process.on('exit', killAll);
process.on('SIGINT', () => { killAll(); process.exit(130); });

async function api(p, { method = 'GET', body, form } = {}) {
  const init = { method, headers: {} };
  if (body !== undefined) { init.headers['content-type'] = 'application/json'; init.body = JSON.stringify(body); }
  if (form) init.body = form;
  const res = await fetch(API + p, init);
  const text = await res.text();
  let json = null; try { json = JSON.parse(text); } catch {}
  return { status: res.status, json, text };
}
async function waitFor(fn, { timeout = 120000, every = 2000, what = 'condition' } = {}) {
  const t0 = Date.now();
  for (;;) {
    const v = await fn();
    if (v) return v;
    if (Date.now() - t0 > timeout) throw new Error(`timed out waiting for ${what}`);
    await sleep(every);
  }
}
const sentences = (s) => (s.match(/[^.!?]+[.!?]+(\s|$)/g) || [s]).length;

// ---------------------------------------------------------------- 0. database, servers
console.log('== setup');
const PG = !!process.env.E2E_DATABASE_URL;
const sql = (q) => uvRun(['python', '-c', `from app.db.base import get_engine; from sqlalchemy import text\nwith get_engine().begin() as c:\n    r = c.execute(text(${JSON.stringify(q)}))\n    print(r.fetchall() if r.returns_rows else 'ok')`]);
let r;
if (PG) {
  for (const q of ['drop schema public cascade', 'create schema public', 'create extension if not exists vector']) { r = sql(q); if (r.status !== 0) break; }
  r = r.status === 0 ? uvRun(['alembic', 'upgrade', 'head']) : r;
  check('schema created by the migrations on PostgreSQL', r.status === 0, r.stderr?.slice(-300));
} else {
  r = uvRun(['python', '-c', 'import app.db.models; from app.db.base import Base, get_engine; Base.metadata.create_all(get_engine())']);
  check('schema created on a fresh SQLite database', r.status === 0, r.stderr?.slice(-300));
}
r = uvRun(['python', '-m', 'app.scripts.seed_sources']);
check('featured sources seeded', r.status === 0, (r.stdout || r.stderr || '').trim().split('\n').pop());

if (!NO_BUILD) {
  console.log('== building the frontend (production build, API url baked in)');
  const b = spawnSync('npm', ['run', 'build'], {
    cwd: path.join(ROOT, 'frontend'), shell: true, encoding: 'utf8',
    env: { ...process.env, NEXT_PUBLIC_API_URL: API, NEXT_PUBLIC_LOCAL_DEV_AUTH: 'true', NEXT_PUBLIC_DEMO_MODE: 'false' },
  });
  check('frontend production build', b.status === 0, b.status === 0 ? '' : (b.stdout + b.stderr).slice(-400));
  if (b.status !== 0) process.exit(1);
}

start('api', 'uv', ['run', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', String(API_PORT), '--no-access-log'], { cwd: path.join(ROOT, 'backend'), env: baseEnv });
if (!LITE) start('worker', 'uv', ['run', 'python', '-m', 'app.worker'], { cwd: path.join(ROOT, 'backend'), env: baseEnv });
start('web', 'npx', ['next', 'start', '-p', String(WEB_PORT)], { cwd: path.join(ROOT, 'frontend'), env: { ...process.env, PORT: String(WEB_PORT), NEXTAUTH_URL: WEB, NEXTAUTH_SECRET: 'e2e-only-secret-not-used-anywhere-else-0123456789' } });
await waitFor(async () => { try { return (await api('/health')).status === 200; } catch { return false; } }, { timeout: 120000, what: 'API /health' });
await waitFor(async () => { try { return (await fetch(WEB)).status < 500; } catch { return false; } }, { timeout: 120000, what: 'web server' });

// ---------------------------------------------------------------- 1. API basics
console.log('== api basics');
check('GET /health', (await api('/health')).json?.status === 'ok');
const me = await api('/me');
check('local dev user is an approver', me.json?.email === 'e2e@example.com' && me.json?.role === 'approver', JSON.stringify(me.json));
check('CORS allows the web origin and not others', await (async () => {
  const ok = await fetch(API + '/health', { headers: { origin: WEB } });
  const bad = await fetch(API + '/health', { headers: { origin: 'https://evil.example' } });
  return ok.headers.get('access-control-allow-origin') === WEB && !bad.headers.get('access-control-allow-origin');
})());

// ---------------------------------------------------------------- 2. response loop (live LLM)
console.log('== response loop');
const REPEAT = [
  'What is exit load in a mutual fund?',
  'Can you explain what exit load means?',
  'What does exit load mean for mutual funds?',
  'Explain exit load in mutual funds',
  'exit load meaning in mutual funds',
];
const PAN = 'ABCDE1234F';
const Q = [
  ...REPEAT.map((text) => ({ text, expect: ['FACTUAL_LOOKUP', 'CANONICAL_REUSE', 'FALLBACK_NOT_COVERED'], tag: 'repeat' })),
  { text: 'Which mutual fund should I invest in this year?', expect: ['REFUSE_ADVICE'] },
  { text: 'Where is my redemption money?', expect: ['REFUSE_ACCOUNT'] },
  { text: "I can't log in to the Groww app", expect: ['APP_TROUBLE'] },
  { text: 'What is the weather in Mumbai today?', expect: ['OUT_OF_DOMAIN', 'REFUSE_ADVICE'] },
  { text: `My PAN is ${PAN}, how do I complete KYC for mutual funds?`, expect: ['FACTUAL_LOOKUP', 'FALLBACK_NOT_COVERED', 'REFUSE_ACCOUNT'], tag: 'pii' },
];
for (const q of Q) { const res = await api('/questions', { method: 'POST', body: { text: q.text } }); q.id = res.json?.id; q.pii = res.json?.pii_redacted; }
check('all questions accepted', Q.every((q) => q.id), JSON.stringify(Q.map((q) => q.id)));
check('the PAN question was redacted at intake', Q.find((q) => q.tag === 'pii')?.pii === true);

const draftsByQ = async () => {
  const rows = [...((await api('/queue?status=ready')).json || []), ...((await api('/queue?status=flagged')).json || [])];
  return new Map(rows.map((x) => [x.question.id, x]));
};
let got;
try {
  got = await waitFor(async () => { const m = await draftsByQ(); return Q.every((q) => m.has(q.id)) ? m : null; }, { timeout: 12 * 60000, every: 5000, what: 'every question to get a draft' });
  check('every question got a draft (ready or flagged)', true);
} catch (e) { got = await draftsByQ(); check('every question got a draft (ready or flagged)', false, `${got.size}/${Q.length}: ${e.message}`); }

for (const q of Q) {
  const x = got.get(q.id); if (!x) continue;
  const d = x.draft;
  check(`route for "${q.text.slice(0, 48)}" is one of ${q.expect.join('|')}`, q.expect.includes(d.route), `${d.route} / ${d.status}`, q.expect.length === 1);
  check(`draft ≤3 sentences, one citation, footer: "${q.text.slice(0, 32)}"`, sentences(d.body) <= 3 && /^https?:\/\//.test(d.citation_url) && /Last updated/.test(d.footer) && !/https?:\/\//.test(d.body), `${sentences(d.body)} sentences`);
}
check('no PAN in any stored question or draft', !JSON.stringify([...got.values()]).includes(PAN));
const app = got.get(Q.find((q) => /log in/.test(q.text))?.id);
check('app-trouble reply gives the fixed steps (D5)', /update the app/i.test(app?.draft?.body || '') && /Help section/.test(app?.draft?.body || ''));
check('the app-trouble question needed no LLM reviewer flags', app ? !app.flags.some((f) => f.layer === 'llm') : false, '', false);

// ---------------------------------------------------------------- 3. browser: queue
console.log('== browser');
const EDGE = 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe';
const browser = await chromium.launch({ channel: 'chrome', headless: true }).catch(() => chromium.launch({ executablePath: EDGE, headless: true }));
const page = await (await browser.newContext({ viewport: { width: 1360, height: 900 } })).newPage();
const consoleErrors = [];
page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text()); });
page.on('pageerror', (e) => consoleErrors.push(String(e)));
const shot = (name) => page.screenshot({ path: path.join(OUT, `${name}.png`), fullPage: true });

await page.goto(`${WEB}/queue`, { waitUntil: 'networkidle' });
await page.waitForFunction(() => /exit load|log in|which mutual fund/i.test(document.body.innerText), null, { timeout: 30000 }).catch(() => {});
const queueText = await page.innerText('body');
check('queue page renders without a sign-in wall', !/sign in with google/i.test(queueText) && /queue/i.test(queueText));
check('queue shows a drafted question', queueText.includes("I can't log in") || queueText.includes('exit load') || queueText.includes('Which mutual fund'), queueText.slice(0, 120).replace(/\n/g, ' '));
check('queue never shows the PAN', !queueText.includes(PAN));
await shot('queue');
const approveBtn = page.getByRole('button', { name: /approve draft/i }).first();
await approveBtn.waitFor({ timeout: 30000 }).catch(() => {});
if (await approveBtn.count()) {
  await approveBtn.click();
  await sleep(2500);
  const approved = await api('/queue?status=approved');
  check('approving a draft in the UI is recorded by the API', (approved.json || []).length >= 1, `${(approved.json || []).length} approved`);
} else check('queue has an Approve Draft button', false, 'none visible');

// ---------------------------------------------------------------- 4. weekly loop (live LLM)
console.log('== weekly loop');
const csv = fs.readdirSync(path.join(ROOT, 'data', 'incoming')).find((f) => /^reviews-.*\.csv$/.test(f));
const lines = fs.readFileSync(path.join(ROOT, 'data', 'incoming', csv), 'utf8').split('\n');
const week = lines.filter((l, i) => i === 0 || l.includes(',2026-W48,'));
const reviewsText = week.join('\n');
const form = new FormData();
form.append('file', new Blob([reviewsText], { type: 'text/csv' }), 'reviews-W48.csv');
const up = await api('/weekly-runs/upload', { method: 'POST', form });
check('reviews CSV uploaded', up.status === 201 && up.json.rows_kept > 50, JSON.stringify(up.json));
// Test fixture: the questions were asked "this week" (W51); the reviews are W48. Re-date them so the connection has data.
r = sql('update questions set iso_year=2026, iso_week=48');
check('questions re-dated to the reviews week (fixture)', r.status === 0, r.stderr);
const trig = await api('/weekly-runs', { method: 'POST', body: WEEK });
check('weekly run queued', trig.status === 202, trig.text);
let run;
try {
  run = await waitFor(async () => {
    const list = (await api('/weekly-runs')).json || [];
    const x = list.find((y) => y.iso_week === 48);
    return x && ['awaiting_approval', 'needs_attention', 'failed', 'completed'].includes(x.status) ? x : null;
  }, { timeout: 15 * 60000, every: 5000, what: 'the weekly run to finish' });
} catch (e) { check('weekly run finished', false, e.message); }
let detail = null;
if (run) {
  check('weekly run reached awaiting_approval', run.status === 'awaiting_approval', `${run.status} ${run.attention_reason || ''}`, false);
  detail = (await api(`/weekly-runs/${run.id}`)).json;
  const themes = detail.pulse?.themes || detail.themes || [];
  check('≤5 themes', themes.length >= 1 && themes.length <= 5, `${themes.length} themes`);
  const pulseText = detail.pulse?.body || detail.pulse?.text || JSON.stringify(detail.pulse || {});
  check('pulse ≤250 words', (detail.pulse?.word_count ?? pulseText.split(/\s+/).length) <= 250, `${detail.pulse?.word_count}`, false);
  const quotes = detail.pulse?.quotes || detail.quotes || [];
  check('3 quotes, each verbatim in the uploaded reviews', quotes.length === 3 && quotes.every((x) => reviewsText.includes((x.text || x.quote || '').trim().slice(0, 40))), `${quotes.length} quotes`, false);
  const rq = detail.repeated_questions || [];
  check('a question asked ≥5 times surfaces in the pulse (loop connection)', rq.some((x) => x.count >= 5), JSON.stringify(rq), false);
  check('actions were created for approval', (detail.actions || []).length >= 2, `${(detail.actions || []).length} actions`, false);
}

await page.goto(`${WEB}/pulse`, { waitUntil: 'networkidle' });
await page.waitForURL(/\/pulse\/2026-W\d+/, { timeout: 15000 }).catch(() => {});
check('/pulse redirects to the newest run, not a fixed week', /\/pulse\/2026-W48/.test(page.url()), page.url());
await sleep(1500);
const pulseBody = await page.innerText('body');
check('pulse page shows the run and its themes', /W48|week 48/i.test(pulseBody) && (detail?.pulse?.themes || detail?.themes || []).some((t) => pulseBody.includes(t.label || t.name || '\u0000')) , pulseBody.slice(0, 100).replace(/\n/g, ' '), false);
await shot('pulse');

// ---------------------------------------------------------------- 5. approvals (mock MCP)
console.log('== approvals');
await page.goto(`${WEB}/approvals`, { waitUntil: 'networkidle' });
await shot('approvals-before');
let clicks = 0;
for (let i = 0; i < 12; i++) {
  const btn = page.getByRole('button', { name: /^approve (&|and) |^approve draft creation/i }).first();
  if (!(await btn.count())) break;
  await btn.click().catch(() => {});
  clicks++;
  await sleep(2500);
  await page.reload({ waitUntil: 'networkidle' });
}
check('actions approved through the UI', clicks >= 1, `${clicks} clicks`, false);
await waitFor(async () => (await api('/actions?status=awaiting_approval')).json?.length === 0, { timeout: 120000, every: 3000, what: 'worker to execute approvals' }).catch(() => {});
const executed = (await api('/actions?status=executed')).json || [];
check('approved actions were executed by the worker', executed.length >= 1, `${executed.length} executed`, false);
const mock = sql('select tool, count(*) from mcp_mock_calls group by tool');
check('the MCP calls were recorded in MOCK mode (nothing reached Google)', /gmail|google_docs/.test(mock.stdout), mock.stdout.trim(), false);
await shot('approvals-after');

// ---------------------------------------------------------------- 6. loop connection: published explainer is reused
console.log('== explainer reuse');
const exps = (await api('/explainers')).json || [];
const pub = exps.find((e) => e.status === 'published');
check('an explainer is published after approval', !!pub, `${exps.map((e) => e.status).join(',')}`, false);
if (pub) {
  const askText = pub.title || pub.confusion || pub.code;
  const q2 = await api('/questions', { method: 'POST', body: { text: `${askText}?` } });
  const d2 = await waitFor(async () => { const m = await draftsByQ(); return m.get(q2.json.id) || null; }, { timeout: 4 * 60000, every: 4000, what: 'the reuse question' }).catch(() => null);
  check('a question matching the published explainer is answered by canonical reuse', d2?.draft?.route === 'CANONICAL_REUSE', `${d2?.draft?.route} (asked: ${askText})`, false);
}
await page.goto(`${WEB}/explainers`, { waitUntil: 'networkidle' });
check('explainers page renders', /explainer/i.test(await page.innerText('body')));
await shot('explainers');

// ---------------------------------------------------------------- 7. sources
console.log('== sources');
const src = (await api('/sources')).json || [];
check('sources listed with last-checked dates', src.length > 5 && src.every((s) => s.last_checked_at), `${src.length} sources`);
await page.goto(`${WEB}/sources`, { waitUntil: 'networkidle' });
check('sources page renders and lists a citable source', /groww|sebi|amfi/i.test(await page.innerText('body')));
await shot('sources');

// ---------------------------------------------------------------- 8. hygiene
const m = (await api('/metrics')).json;
check('no dead jobs', !(m?.jobs?.dead > 0), JSON.stringify(m?.jobs));
const apiLog = fs.readFileSync(path.join(OUT, 'api.log'), 'utf8');
check('no PAN in the API log', !apiLog.includes(PAN));
check('no PAN in the worker log', !fs.readFileSync(path.join(OUT, 'worker.log'), 'utf8').includes(PAN));
const real = consoleErrors.filter((e) => !/favicon|Failed to load resource.*(401|404)/i.test(e));
check('no browser console errors', real.length === 0, real.slice(0, 3).join(' | '), false);

await browser.close();
if (LITE && process.platform === 'win32') {  // the number that decides whether a small host can run this
  const ps = spawnSync('powershell', ['-NoProfile', '-Command', "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'app.main:app' } | ForEach-Object { (Get-Process -Id $_.ProcessId -ErrorAction SilentlyContinue).PeakWorkingSet64 } | Sort-Object -Descending | Select-Object -First 1"], { encoding: 'utf8' });
  console.log(`API+worker process peak memory over the whole run: ${(Number(ps.stdout.trim()) / 1e6).toFixed(0)} MB`);
}
killAll();
const hardFail = results.filter((x) => !x.ok && x.hard);
const warn = results.filter((x) => !x.ok && !x.hard);
console.log(`\n${results.length - hardFail.length - warn.length} passed, ${hardFail.length} failed, ${warn.length} warnings. Screenshots and logs: ${OUT}`);
fs.writeFileSync(path.join(OUT, 'result.json'), JSON.stringify(results, null, 2));
process.exit(hardFail.length ? 1 : 0);
