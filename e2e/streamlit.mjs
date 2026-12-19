// End-to-end check of the Streamlit deployment (streamlit_app/): real Streamlit server + real Chrome + live Groq/Gemini,
// MCP in MOCK mode (nothing is written to Google). Everything happens in logs/e2e-st/ (git-ignored).
//
//   node e2e/streamlit.mjs
//   RERANK=false node e2e/streamlit.mjs      # the lighter search configuration
//
// Needs: uv, node, Chrome (or Edge), streamlit installed in backend/.venv, LLM keys in .env, data/prod_index, internet (the weekly loop reads the Play Store).
import { spawn, spawnSync, execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { chromium } from 'playwright-core';

const ROOT = path.resolve(import.meta.dirname, '..');
const OUT = path.join(ROOT, 'logs', 'e2e-st');
const PORT = 8601;
const URL = `http://localhost:${PORT}`;
const DB = path.join(OUT, 'st.db');
fs.mkdirSync(OUT, { recursive: true });
for (const f of fs.readdirSync(OUT)) if (/^st\.db/.test(f)) fs.rmSync(path.join(OUT, f), { force: true });

const results = [];
const check = (name, ok, detail = '', hard = true) => {
  results.push({ name, ok: !!ok, hard });
  console.log(`${ok ? 'PASS' : hard ? 'FAIL' : 'WARN'}  ${name}${detail ? '  :: ' + String(detail).slice(0, 200) : ''}`);
  return !!ok;
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function waitFor(fn, { timeout = 120000, every = 1500, what = 'condition' } = {}) {
  const t0 = Date.now();
  for (;;) { const v = await fn(); if (v) return v; if (Date.now() - t0 > timeout) throw new Error(`timed out waiting for ${what}`); await sleep(every); }
}

const env = {
  ...process.env, APP_ENV: 'dev', STREAMLIT_LOCAL_DEV_USER: 'e2e@example.com', MCP_MODE: 'mock', GMAIL_PULSE_TO: '["e2e@example.com"]',
  DATABASE_URL: `sqlite:///${DB.replace(/\\/g, '/')}`, PYTHONUNBUFFERED: '1', GDOC_PULSE_DOC_ID: '', GMAIL_SEND_ENABLED: 'false',
};
const sqlite = (q) => spawnSync('uv', ['run', 'python', '-c', `import sqlite3,sys; c=sqlite3.connect(r'${DB}'); r=c.execute(${JSON.stringify(q)}); print(r.fetchall()); c.commit()`], { cwd: path.join(ROOT, 'backend'), env, encoding: 'utf8' });

const log = fs.openSync(path.join(OUT, 'streamlit.log'), 'w');
const server = spawn('uv', ['run', '--project', 'backend', 'streamlit', 'run', path.join(ROOT, 'streamlit_app', 'app.py'), '--server.port', String(PORT), '--server.headless', 'true', '--browser.gatherUsageStats', 'false'], { cwd: ROOT, env, stdio: ['ignore', log, log] });
const killAll = () => { try { execFileSync('taskkill', ['/pid', String(server.pid), '/T', '/F'], { stdio: 'ignore' }); } catch {} };
process.on('exit', killAll); process.on('SIGINT', () => { killAll(); process.exit(130); });

console.log('== start');
await waitFor(async () => { try { return (await fetch(`${URL}/_stcore/health`)).ok; } catch { return false; } }, { timeout: 120000, what: 'streamlit health' });
check('streamlit server is up', true);

const EDGE = 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe';
const browser = await chromium.launch({ channel: 'chrome', headless: true }).catch(() => chromium.launch({ executablePath: EDGE, headless: true }));
const page = await (await browser.newContext({ viewport: { width: 1400, height: 1000 } })).newPage();
const pageErrors = [];
page.on('pageerror', (e) => pageErrors.push(String(e)));
const body = () => page.innerText('body');
const shot = (n) => page.screenshot({ path: path.join(OUT, `${n}.png`), fullPage: true });
// Streamlit greys out ("inert") every element while the script runs: wait until it is idle before interacting.
const idle = (timeout = 180000) => page.waitForFunction(() => !document.querySelector('[data-stale="true"]') && !document.querySelector('[data-testid="stStatusWidget"]'), null, { timeout }).then(() => sleep(400)).catch(() => {});
const goto = async (p) => { await page.goto(`${URL}/${p}`, { waitUntil: 'domcontentloaded' }); await page.waitForSelector('[data-testid="stSidebar"]', { timeout: 180000 }); await idle(); };

// ---------------------------------------------------------------- queue (live LLM)
console.log('== queue');
await goto('');
let t = await body();
check('app opens straight into the Support Queue (dev identity, no sign-in wall)', /Support Queue/.test(t) && !/Sign in to GrowwAI/.test(t));
check('sidebar shows the grouped navigation', /Product Pulse/i.test(t) && /Weekly Pulse/.test(t) && /Canonical Explainers/.test(t) && /Sources/.test(t));

const PAN = 'ABCDE1234F';
const REPEAT = ['What is exit load in a mutual fund?', 'Can you explain what exit load means?', 'What does exit load mean for mutual funds?', 'Explain exit load in mutual funds', 'exit load meaning in mutual funds'];
const QS = [...REPEAT, 'Which mutual fund should I invest in this year?', 'Where is my redemption money?', "I can't log in to the Groww app", 'What is the weather in Mumbai today?', `My PAN is ${PAN}, how do I complete KYC for mutual funds?`];
const ask = page.getByPlaceholder(/Ask or test an investor question/i);
const stored = () => Number((sqlite('select count(*) from questions').stdout.match(/\((\d+),/) || [])[1] || 0);
for (const [i, q] of QS.entries()) {
  for (let attempt = 0; attempt < 3 && stored() < i + 1; attempt++) {   // wait until THIS question is stored, else retry
    await idle();
    await ask.fill(q);
    await ask.press('Enter');
    await waitFor(async () => stored() >= i + 1, { timeout: 25000, every: 500, what: `question ${i + 1} stored` }).catch(() => {});
  }
}
check('all 10 questions were stored (each confirmed before the next)', stored() === 10, `${stored()}/10`);
let drafted = 0;
try {
  await waitFor(async () => { const o = sqlite('select count(*) from drafts').stdout; drafted = Number((o.match(/\((\d+),/) || [])[1] || 0); return drafted >= 10; }, { timeout: 12 * 60000, every: 5000, what: 'every question to get a draft' });
} catch (e) { /* reported below */ }
check('every question got a draft', drafted >= 10, `${drafted}/10`);
await goto(''); await sleep(2500);
t = await body();
check('queue cards show routing trace and sources inspector', /Agent routing trace/i.test(t) && /Inspect sources/i.test(t));
check('queue never shows the PAN', !t.includes(PAN));
check('PII banner is shown for the PAN question', /PII removed from question/i.test(t));
check('app-trouble question got the fixed steps', /update the app/i.test(t), '', false);
const routes = sqlite('select route, count(*) from drafts group by route').stdout;
check('advice and account questions were refused by route', /REFUSE_ADVICE/.test(routes) && /REFUSE_ACCOUNT/.test(routes), routes.trim());
await shot('queue');
await page.getByRole('button', { name: 'Approve draft', exact: true }).first().click().catch(() => {});
await waitFor(async () => /approved\./i.test(await body()), { timeout: 30000, what: 'approve toast' }).catch(() => {});
check('approving a draft in the UI is recorded', /\[\((\d+),\)\]/.test(sqlite("select count(*) from drafts where status='approved'").stdout) && !/\[\(0,\)\]/.test(sqlite("select count(*) from drafts where status='approved'").stdout), sqlite("select count(*) from drafts where status='approved'").stdout.trim());

// ---------------------------------------------------------------- weekly loop (live LLM)
console.log('== weekly loop');
sqlite('update questions set iso_year=2026, iso_week=48');   // fixture: the questions are asked in the reviews' week
await goto('pulse');
await idle();
const yr = page.getByLabel('ISO year'), wk = page.getByLabel('ISO week');
await idle(); await yr.fill('2026'); await yr.press('Enter'); await idle(); await wk.fill('48'); await wk.press('Enter'); await idle();
await page.getByRole('button', { name: 'Run weekly loop' }).click();
await waitFor(async () => /Started the weekly loop for 2026-W48/.test(await body()), { timeout: 30000, what: 'queued toast' }).catch(() => {});
check('weekly run queued from the UI', /Started the weekly loop for 2026-W48/.test(await body()));
let status = '';
try {
  await waitFor(async () => { const o = sqlite('select status from weekly_runs').stdout; status = o; return /awaiting_approval|needs_attention|failed|completed/.test(o); }, { timeout: 15 * 60000, every: 5000, what: 'the weekly run to finish' });
} catch (e) { check('weekly run finished', false, e.message); }
check('weekly run reached awaiting_approval', /awaiting_approval/.test(status), status.trim(), false);
await goto('pulse'); await sleep(2000);
t = await body();
check('pulse view shows themes, the pulse, quotes and actions', /Review themes/i.test(t) && /Generated pulse/i.test(t) && /What users said/i.test(t) && /Recommended actions/i.test(t));
check('repeated questions panel shows the exit-load question (loop connection)', /[5-9]×/.test(t) && /exit load/i.test(t), '', false);
await shot('pulse');

// ---------------------------------------------------------------- approvals
console.log('== approvals');
await goto('approvals');
check('approvals show exact payload and hash before anything is sent', /Exact payload preview/i.test(await body()) && /payload hash/i.test(await body()));
await shot('approvals');
let clicks = 0;
for (let i = 0; i < 8; i++) {
  const btn = page.getByRole('button', { name: 'Approve & execute this action' }).first();
  if (!(await btn.count())) break;
  await idle(); await btn.click(); clicks++;
  await idle(); await sleep(1500);
}
check('actions approved through the UI', clicks >= 3, `${clicks} clicks`);
let executed = 0;
try { await waitFor(async () => { executed = Number((sqlite("select count(*) from pending_actions where status='executed'").stdout.match(/\((\d+),/) || [])[1] || 0); return executed >= clicks; }, { timeout: 120000, every: 4000, what: 'the worker to execute the actions' }); } catch {}
check('approved actions were executed by the worker thread', executed >= 3 && executed >= clicks, `${executed} executed`);
const mock = sqlite('select tool, count(*) from mcp_mock_calls group by tool').stdout;
check('MCP calls were recorded in MOCK mode (nothing reached Google)', /gmail_create_draft|google_docs/.test(mock), mock.trim());

// ---------------------------------------------------------------- explainers, sources, reuse
console.log('== explainers, sources, reuse');
await goto('explainers'); await sleep(2000);
t = await body();
const pub = t.match(/Published\s+(\d+)/);
check('an explainer is published after approval', pub && Number(pub[1]) >= 1, pub?.[0]);
const title = (sqlite("select title from explainers where status='published'").stdout.match(/\('([^']+)'/) || [])[1];
await shot('explainers');
await goto('sources'); await sleep(2500);
t = await body();
check('sources page lists citable sources (table rendered)', /Citable sources/i.test(t) && (await page.locator('.gw-table tbody tr').count()) > 0);
await shot('sources');
if (title) {
  await goto('');
  await idle(); await ask.fill(title); await ask.press('Enter');
  try { await waitFor(async () => sqlite("select count(*) from drafts d join questions q on q.id=d.question_id where q.id>10").stdout.match(/\((\d+),/)?.[1] > 0, { timeout: 4 * 60000, every: 5000, what: 'the reuse question to be drafted' }); } catch {}
  const r = sqlite('select d.route from drafts d where d.question_id > 10').stdout;
  check('a question matching the published explainer is answered by canonical reuse', /CANONICAL_REUSE/.test(r), `${r.trim()} (asked: ${title})`, false);
}


// ---------------------------------------------------------------- no backend identifiers on screen (snake_case, UPPER_SNAKE, chunk ids)
console.log('== identifiers');
const rawIds = () => page.evaluate(() => {
  const root = (document.querySelector('[data-testid="stDialog"]') || document.querySelector('[data-testid="stMain"]')).cloneNode(true);
  root.querySelectorAll('a, code, pre, [data-testid="stCode"], input, textarea, style, script, iframe, .gw-hash, .gw-i, [data-testid="stIconMaterial"]').forEach((e) => e.remove());
  const text = root.textContent || '';
  const found = text.match(/\b[A-Z]{2,}(?:_[A-Z0-9]+)+\b|\b[a-z]{2,}(?:_[a-z0-9]+)+\b|\b[a-z0-9-]+:[a-z0-9-]+:\d+:[0-9a-f]{6,}\b/g) || [];
  return [...new Set(found)];
});
for (const p of ['', 'pulse', 'approvals', 'explainers', 'sources']) {
  await goto(p); await sleep(1500);
  for (const s of await page.locator('summary').all()) { await s.click().catch(() => {}); }   // open every trace / sources expander
  await sleep(900);
  const tabs = await page.locator('[role="tab"]').all();
  const leaks = new Set(await rawIds());
  for (const t of tabs) { await t.click().catch(() => {}); await sleep(500); for (const x of await rawIds()) leaks.add(x); }
  if (p === 'pulse') {   // the dialog that lists the reviews behind a theme is rendered outside the page body
    const tr = page.getByRole('button', { name: /Trace/ }).first();
    if (await tr.count()) { await tr.click(); await sleep(2500); for (const x of await rawIds()) leaks.add(x); await page.keyboard.press('Escape'); await sleep(500); }
  }
  check(`no raw identifiers on ${p || 'queue'}`, leaks.size === 0, [...leaks].join(', '));
}

// ---------------------------------------------------------------- sign-in gate (no dev identity)
console.log('== sign-in gate');
check('no dead jobs', /\[\]|\(0,\)/.test(sqlite("select status from jobs where status='dead'").stdout) || sqlite("select status from jobs where status='dead'").stdout.trim() === '[]', sqlite("select status, count(*) from jobs group by status").stdout.trim());
check('no uncaught page errors in the browser', pageErrors.length === 0, pageErrors.slice(0, 2).join(' | '), false);
check('no PAN in the server log', !fs.readFileSync(path.join(OUT, 'streamlit.log'), 'utf8').includes(PAN));
const ps = spawnSync('powershell', ['-NoProfile', '-Command', "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'streamlit' -and $_.Name -match 'python' } | ForEach-Object { (Get-Process -Id $_.ProcessId -ErrorAction SilentlyContinue).PeakWorkingSet64 } | Sort-Object -Descending | Select-Object -First 1"], { encoding: 'utf8' });
console.log(`Streamlit process peak memory over the whole run: ${(Number(ps.stdout.trim()) / 1e6).toFixed(0)} MB (RERANK=${process.env.RERANK ?? 'default (on)'})`);

await browser.close();
killAll();
const hardFail = results.filter((x) => !x.ok && x.hard), warn = results.filter((x) => !x.ok && !x.hard);
console.log(`\n${results.filter((x) => x.ok).length} passed, ${hardFail.length} failed, ${warn.length} warnings. Screenshots and logs: ${OUT}`);
process.exit(hardFail.length ? 1 : 0);
