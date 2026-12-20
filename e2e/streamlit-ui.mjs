// UI check of the Streamlit app: both themes on every page, the theme switch, fonts, the CSV popover, the theme-trace dialog and
// the mobile layout. No LLM and no network: it starts its own server on an empty SQLite database (MCP mock), or, with
// E2E_URL=http://localhost:8601, drives a server you already run (use that to check a database that has real data).
//
//   node e2e/streamlit-ui.mjs
//
// Needs: uv, node, Chrome (or Edge), streamlit installed in backend/.venv. Screenshots land in logs/e2e-st-ui/ (git-ignored).
import { spawn, execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { chromium } from 'playwright-core';

const ROOT = path.resolve(import.meta.dirname, '..');
const OUT = path.join(ROOT, 'logs', 'e2e-st-ui');
const PORT = 8602;
const URL = process.env.E2E_URL || `http://localhost:${PORT}`;
fs.mkdirSync(OUT, { recursive: true });
const DB = path.join(OUT, 'ui.db');
for (const f of fs.readdirSync(OUT)) if (/^ui\.db/.test(f)) fs.rmSync(path.join(OUT, f), { force: true });

const results = [];
const check = (name, ok, detail = '', hard = true) => {
  results.push({ name, ok: !!ok, hard });
  console.log(`${ok ? 'PASS' : hard ? 'FAIL' : 'WARN'}  ${name}${detail ? '  :: ' + String(detail).slice(0, 200) : ''}`);
  return !!ok;
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function waitFor(fn, { timeout = 120000, every = 1000, what = 'condition' } = {}) {
  const t0 = Date.now();
  for (;;) { const v = await fn(); if (v) return v; if (Date.now() - t0 > timeout) throw new Error(`timed out waiting for ${what}`); await sleep(every); }
}

let server = null;
const killAll = () => { if (server) try { execFileSync('taskkill', ['/pid', String(server.pid), '/T', '/F'], { stdio: 'ignore' }); } catch {} };
if (!process.env.E2E_URL) {
  const env = { ...process.env, APP_ENV: 'dev', STREAMLIT_LOCAL_DEV_USER: 'ui@example.com', MCP_MODE: 'mock', GMAIL_PULSE_TO: '["ui@example.com"]', GMAIL_SEND_ENABLED: 'false', GDOC_PULSE_DOC_ID: '', PLAY_STORE_FETCH: 'false', RERANK: 'false', DATABASE_URL: `sqlite:///${DB.replace(/\\/g, '/')}`, PYTHONUNBUFFERED: '1' };
  const log = fs.openSync(path.join(OUT, 'streamlit.log'), 'w');
  server = spawn('uv', ['run', '--project', 'backend', 'streamlit', 'run', path.join(ROOT, 'streamlit_app', 'app.py'), '--server.port', String(PORT), '--server.headless', 'true', '--browser.gatherUsageStats', 'false'], { cwd: ROOT, env, stdio: ['ignore', log, log] });
  process.on('exit', killAll); process.on('SIGINT', () => { killAll(); process.exit(130); });
}
console.log('== start');
await waitFor(async () => { try { return (await fetch(`${URL}/_stcore/health`)).ok; } catch { return false; } }, { timeout: 120000, what: 'streamlit health' });
check('streamlit server is up', true);

const EDGE = 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe';
const browser = await chromium.launch({ channel: 'chrome', headless: true }).catch(() => chromium.launch({ executablePath: EDGE, headless: true }));
const page = await (await browser.newContext({ viewport: { width: 1400, height: 1000 } })).newPage();
const pageErrors = [];
page.on('pageerror', (e) => pageErrors.push(String(e)));
const body = () => page.innerText('body');
const shot = (n) => page.screenshot({ path: path.join(OUT, `${n}.png`) });
const idle = (timeout = 120000) => page.waitForFunction(() => !document.querySelector('[data-stale="true"]') && !document.querySelector('[data-testid="stStatusWidget"]'), null, { timeout }).then(() => sleep(400)).catch(() => {});
const goto = async (p) => { await page.goto(`${URL}/${p}`, { waitUntil: 'domcontentloaded' }); await page.waitForSelector('.st-key-topnav', { timeout: 180000 }); await idle(); };

// ---------------------------------------------------------------- design system: both themes on every page, switch, fonts, mobile
console.log('== themes and layout');
const toggle = (mode) => page.getByRole('button', { name: mode === 'light' ? 'Light theme' : 'Dark theme' }).click();
const attr = () => page.evaluate(() => document.documentElement.getAttribute('data-gw'));
const lumOf = (css) => { const m = css.match(/[\d.]+/g).map(Number); const f = (x) => { x /= 255; return x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4; }; return 0.2126 * f(m[0]) + 0.7152 * f(m[1]) + 0.0722 * f(m[2]); };
const contrastOf = (a, b) => { const [hi, lo] = [lumOf(a), lumOf(b)].sort((x, y) => y - x); return (hi + 0.05) / (lo + 0.05); };
await goto(''); await sleep(1500);
check('with nothing saved the theme follows the system (this browser reports light)', (await attr()) === 'light' && (await page.evaluate(() => document.documentElement.getAttribute('data-gw-pref'))) === 'system', await attr());
check('Material icons and Inter are loaded; the mono font is served (no emoji or fallback fonts)', await page.evaluate(async () => { await document.fonts.ready; const mono = await fetch('app/static/fonts/jetbrains-mono-latin.woff2'); return ['16px "Material Symbols Rounded"', '16px "Inter"'].every((f) => document.fonts.check(f)) && [...document.fonts].some((f) => f.family.includes('Inter') && f.status === 'loaded') && mono.ok; }));
for (const mode of ['dark', 'light']) {
  if ((await attr()) !== mode) { await toggle(mode); await sleep(400); }
  check(`theme switch applies "${mode}" instantly`, (await attr()) === mode);
  const colours = await page.evaluate(() => ({ bg: getComputedStyle(document.querySelector('[data-testid="stMain"]')).backgroundColor, side: getComputedStyle(document.querySelector('.st-key-topnav').parentElement).backgroundColor, h1: getComputedStyle(document.querySelector('.gw-head h1')).color, stat: getComputedStyle(document.querySelector('.gw-stat .v')).color }));
  check(`${mode}: page title and figures are readable on the canvas (WCAG AA)`, contrastOf(colours.h1, colours.bg) >= 4.5 && contrastOf(colours.stat, colours.bg) >= 4.5, JSON.stringify(colours));
  check(`${mode}: the top bar follows the theme`, mode === 'dark' ? lumOf(colours.side) < 0.1 : lumOf(colours.side) > 0.8, colours.side);
  for (const p of ['', 'pulse', 'approvals', 'explainers', 'sources']) {
    await goto(p); await sleep(1200);
    const bad = await page.evaluate(() => { const bg = getComputedStyle(document.querySelector('[data-testid="stMain"]')).backgroundColor; const out = []; for (const sel of ['.gw-head h1', '.gw-head p', '.st-key-topnav a[data-testid="stPageLink-NavLink"]']) { const e = document.querySelector(sel); if (e) out.push([sel, getComputedStyle(e).color, bg]); } return out; });
    const lows = bad.filter(([, fg, bg]) => contrastOf(fg, bg) < 3).map(([s]) => s);
    check(`${mode} / ${p || 'queue'}: text stays legible`, lows.length === 0, lows.join(', '));
    await shot(`theme-${mode}-${p || 'queue'}`);
  }
  await goto(''); await sleep(800);
}
await page.reload({ waitUntil: 'domcontentloaded' }); await page.waitForSelector('.st-key-topnav'); await idle();
check('the chosen theme survives a reload', (await attr()) === 'light', await attr());
await toggle('dark');
await page.reload({ waitUntil: 'domcontentloaded' }); await page.waitForSelector('.st-key-topnav'); await idle();
check('a dark choice also survives a reload', (await attr()) === 'dark', await attr());
// ---------------------------------------------------------------- follow the system theme, with a Light / Dark / System switch
console.log('== system theme');
const sysPage = async (scheme, saved) => {
  const ctx = await browser.newContext({ viewport: { width: 1400, height: 900 }, colorScheme: scheme });
  if (saved) await ctx.addInitScript((v) => { try { if (!sessionStorage.getItem('gw-seeded')) { localStorage.setItem('growwai-theme', v); sessionStorage.setItem('gw-seeded', '1'); } } catch (e) {} }, saved);
  const pg = await ctx.newPage();
  await pg.goto(`${URL}/`, { waitUntil: 'domcontentloaded' }); await pg.waitForSelector('.st-key-topnav', { timeout: 180000 }); await sleep(1500);
  return pg;
};
const state = (pg) => pg.evaluate(() => ({ shown: document.documentElement.getAttribute('data-gw'), pref: document.documentElement.getAttribute('data-gw-pref'), saved: localStorage.getItem('growwai-theme'), bg: getComputedStyle(document.querySelector('[data-testid="stMain"]')).backgroundColor, pressed: [...document.querySelectorAll('.gw-seg button[aria-pressed="true"]')].map((b) => b.dataset.mode) }));
const pressBtn = (pg, label) => pg.getByRole('button', { name: label }).click();
let sp = await sysPage('dark', null);
let st = await state(sp);
check('dark system, nothing saved: the app opens dark and System is the pressed choice', st.shown === 'dark' && st.pref === 'system' && st.pressed.join() === 'system' && lumOf(st.bg) < 0.1, JSON.stringify(st));
const paint = await sp.evaluate(() => { const r = document.documentElement; const was = r.getAttribute('data-gw'); r.removeAttribute('data-gw'); const dark = getComputedStyle(r).getPropertyValue('--gw-bg').trim(); r.setAttribute('data-gw', 'light'); const light = getComputedStyle(r).getPropertyValue('--gw-bg').trim(); r.setAttribute('data-gw', was); return { dark, light }; });
check('no flash: before the script has set a theme a dark system already gets the dark palette, and Light still wins when chosen', paint.dark === '#0e1110' && paint.light === '#f7f7f4', JSON.stringify(paint));
await pressBtn(sp, 'Light theme'); await sleep(400); st = await state(sp);
check('dark system, Light chosen: Light wins and is remembered', st.shown === 'light' && st.saved === 'light' && st.pressed.join() === 'light' && lumOf(st.bg) > 0.8, JSON.stringify(st));
await sp.reload({ waitUntil: 'domcontentloaded' }); await sp.waitForSelector('.st-key-topnav'); await sleep(1500); st = await state(sp);
check('...and the Light choice survives a reload on a dark system', st.shown === 'light' && st.pref === 'light', JSON.stringify(st));
await pressBtn(sp, 'Match the system theme'); await sleep(400); st = await state(sp);
check('System goes back to following the dark system and forgets the saved choice', st.shown === 'dark' && st.pref === 'system' && st.saved === null && st.pressed.join() === 'system', JSON.stringify(st));
await sp.emulateMedia({ colorScheme: 'light' }); await sleep(500); st = await state(sp);
check('while on System the page follows the operating system live (dark to light)', st.shown === 'light' && st.pref === 'system', JSON.stringify(st));
await pressBtn(sp, 'Dark theme'); await sleep(300); await sp.emulateMedia({ colorScheme: 'dark' }); await sp.emulateMedia({ colorScheme: 'light' }); await sleep(400); st = await state(sp);
check('a manual Dark choice ignores later system changes', st.shown === 'dark' && st.pref === 'dark', JSON.stringify(st));
await sp.context().close();
sp = await sysPage('light', null); st = await state(sp);
check('light system, nothing saved: the app opens light', st.shown === 'light' && st.pref === 'system' && lumOf(st.bg) > 0.8, JSON.stringify(st));
await sp.context().close();
sp = await sysPage('light', 'dark'); st = await state(sp);
check('light system, Dark saved earlier: the saved choice wins', st.shown === 'dark' && st.pref === 'dark' && st.pressed.join() === 'dark', JSON.stringify(st));
await shot('theme-saved-dark-on-light-system');
await sp.context().close();
// ---------------------------------------------------------------- the top navigation bar (there is no sidebar)
// ---------------------------------------------------------------- alignment: icons sit on the label's centre line, menu labels sit in the middle of their underline
console.log('== alignment');
const alignment = () => page.evaluate(() => {
  const label = (el) => { const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT); let n, box = null; while ((n = w.nextNode())) { if (!n.textContent.trim() || n.parentElement.closest('.gw-i,[data-testid="stIconMaterial"]')) continue; const r = document.createRange(); r.selectNodeContents(n); const b = r.getBoundingClientRect(); if (b.width) box = box ? { l: Math.min(box.l, b.left), r: Math.max(box.r, b.right), t: Math.min(box.t, b.top), b: Math.max(box.b, b.bottom) } : { l: b.left, r: b.right, t: b.top, b: b.bottom }; } return box; };
  const off = [];
  for (const el of document.querySelectorAll('button, a[data-testid^="stPageLink"]')) {
    if (el.closest('.st-key-topnav') && !el.matches('[data-testid="stPopoverButton"]')) continue;
    const ic = el.querySelector('.gw-i, [data-testid="stIconMaterial"]'); const t = label(el); if (!ic || !t) continue;
    const ib = ic.getBoundingClientRect(); if (!ib.width || !ib.height) continue;
    const d = (t.t + t.b) / 2 - (ib.top + ib.bottom) / 2;
    if (Math.abs(d) > 1.5) off.push(el.innerText.trim().replace(/\n/g, ' ').slice(0, 30) + ' (' + d.toFixed(1) + 'px)');
  }
  const nav = [...document.querySelectorAll('.st-key-topnav a[data-testid="stPageLink-NavLink"]')].map((a) => { const t = label(a); const b = a.getBoundingClientRect(); const cs = getComputedStyle(a); return { name: a.innerText.trim().slice(0, 20), left: +(t.l - b.left - parseFloat(cs.paddingLeft)).toFixed(1) }; });
  return { off, nav };
});
for (const pg of ['', 'pulse', 'approvals', 'explainers']) {
  await goto(pg); await sleep(1200);
  const al = await alignment();
  check(`/${pg || 'queue'}: every icon sits on its label's centre line (within 1.5px)`, al.off.length === 0, al.off.join('; '));
  check(`/${pg || 'queue'}: menu labels start right at the link's left padding, so the underline is centred on them`, al.nav.length >= 5 && al.nav.every((n) => Math.abs(n.left) <= 1.5), JSON.stringify(al.nav.filter((n) => Math.abs(n.left) > 1.5)));
}
console.log('== top bar');
await goto(''); await sleep(800);
check('there is no sidebar and no open/close control', await page.evaluate(() => ['[data-testid="stSidebar"]', '[data-testid="stExpandSidebarButton"]', '[data-testid="stSidebarCollapseButton"]'].every((s) => { const e = document.querySelector(s); return !e || getComputedStyle(e).display === 'none'; })));
check('the current page link is marked in the top bar', await page.evaluate(() => { const a = [...document.querySelectorAll('.st-key-topnav a[data-testid="stPageLink-NavLink"]')].filter((x) => getComputedStyle(x).boxShadow !== 'none'); return a.length === 1 && /Support Queue/.test(a[0].textContent); }));
check('the top bar stays on screen when the page scrolls', await page.evaluate(async () => { const m = document.querySelector('[data-testid="stMain"]'); m.scrollTop = 400; await new Promise((r) => setTimeout(r, 200)); return document.querySelector('.st-key-topnav').getBoundingClientRect().top >= 0 && document.querySelector('.st-key-topnav').getBoundingClientRect().bottom > 0; }));
await page.locator('.st-key-topnav a[data-testid="stPageLink-NavLink"]', { hasText: 'Approvals' }).click(); await idle(); await sleep(800);
check('a top bar link opens its page and marks it current', /approvals/.test(page.url()) && await page.evaluate(() => { const a = [...document.querySelectorAll('.st-key-topnav a[data-testid="stPageLink-NavLink"]')].filter((x) => getComputedStyle(x).boxShadow !== 'none'); return a.length === 1 && /Approvals/.test(a[0].textContent); }));
await page.locator('.st-key-topnav button[data-testid="stPopoverButton"]').click(); await sleep(700);
check('the account menu shows the user and Sign out', /Sign out/.test(await body()) && /Hi, /.test(await body()));
await shot('topbar-account-menu'); await page.keyboard.press('Escape');
await goto('pulse'); await sleep(800);
check('CSV upload is still available as an optional pulse input', await page.getByRole('button', { name: /Upload CSV/ }).count() > 0);
await page.getByRole('button', { name: /Upload CSV/ }).click(); await sleep(700);
check('the CSV popover holds a file input', await page.locator('input[type="file"]').count() > 0);
await page.keyboard.press('Escape');
const themeTrace = page.getByRole('button', { name: /Trace/ }).first();
if (await themeTrace.count()) { await idle(); await themeTrace.click(); await idle(); await sleep(1000); check('tracing a theme opens the reviews behind it', /Reviews behind this theme/.test(await body()) && /RV-\d+/.test(await body())); await shot('theme-trace-dialog'); await page.keyboard.press('Escape'); }
const mobile = await browser.newContext({ viewport: { width: 390, height: 800 }, isMobile: true });
const mp = await mobile.newPage();
await mp.goto(`${URL}/pulse`, { waitUntil: 'domcontentloaded' }); await mp.waitForSelector('[data-testid="stMain"]', { timeout: 180000 }); await sleep(4500);
check('mobile: no horizontal scroll on the pulse page', await mp.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));
check('mobile: all five page links and the account menu are reachable in the top bar', await mp.evaluate(() => { const bar = document.querySelector('.st-key-topnav'); const vis = (e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && r.left >= 0 && r.right <= window.innerWidth + 1; }; return [...bar.querySelectorAll('a[data-testid="stPageLink-NavLink"]')].filter(vis).length === 5 && vis(bar.querySelector('button[data-testid="stPopoverButton"]')); }));
await mp.screenshot({ path: path.join(OUT, 'mobile-pulse.png') });
await mobile.close();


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

check('no uncaught page errors in the browser', pageErrors.length === 0, pageErrors.slice(0, 2).join(' | '));
await browser.close();
killAll();
const hardFail = results.filter((x) => !x.ok && x.hard);
console.log(`\n${results.filter((x) => x.ok).length} passed, ${hardFail.length} failed. Screenshots: ${OUT}`);
process.exit(hardFail.length ? 1 : 0);
