// Crawl the Groww "basics" learning hubs and the articles they link to (robots-aware, same pipeline as groww.mjs).
// Usage: node scripts/collect/groww_basics.mjs [--seeds <url,url>] [--out groww-basics] [--dry 1] [--depth 2] [--max 400] [--prefixes /p/,/blog/]
//   --seeds      comma-separated start pages (default: the two basics hubs)
//   --out        output corpus name -> data/corpus/<out>.jsonl and source "<out>" (default groww-basics)
//   --dry 1      only discover and print the link set; fetch nothing beyond the hubs/link pages
//   --depth N    1 = pages linked from the hubs; 2 = also pages linked from those (default 2)
//   --max N      hard cap on article pages fetched (default 400)
// Output: data/corpus/<out>.jsonl (resumable). URLs already in other groww-* corpus files are not re-saved.
// Tier by path: /p/ = 2 (first-party learning page), /blog/ = 3 (editorial; never citable).
import fs from 'node:fs';
import path from 'node:path';
import * as cheerio from 'cheerio';
import { ROOT, CORPUS_DIR, loadRobots, politeGet, extract, redact, openSink, sha, pool, learnBoilerplate, stripBoilerplate } from './lib.mjs';

const args = Object.fromEntries(process.argv.slice(2).reduce((a, x, i, arr) => (x.startsWith('--') ? [...a, [x.slice(2), arr[i + 1]]] : a), []));
const ORIGIN = 'https://groww.in';
const OUT = args.out ?? 'groww-basics';
const HUBS = args.seeds ? args.seeds.split(',') : ['/p/stock-market-basics', '/p/investment-basics'].map((p) => ORIGIN + p);
const tierOf = (u) => {
  const path = new URL(u).pathname;
  if (path.startsWith('/blog/')) return { tier: 3, kind: 'blog' };
  if (path.startsWith('/help')) return { tier: 2, kind: 'help_index' };
  if (path.startsWith('/trust-and-safety')) return { tier: 2, kind: 'trust_page' };
  return { tier: 2, kind: 'learn_article' };
};
const DEPTH = Number(args.depth ?? 2);
const MAX = Number(args.max ?? 400);
const PREFIXES = (args.prefixes ?? '/p/').split(',');
if (PREFIXES.some((x) => !x.startsWith('/') || /^[A-Za-z]:/.test(x))) {
  console.error(`bad --prefixes ${JSON.stringify(PREFIXES)}; Git Bash rewrites /p/ into a Windows path. Run with MSYS_NO_PATHCONV=1`);
  process.exit(1);
}
const SEL = { selectors: ['#root', '#__next', 'main', 'body'] };

const robotsOk = await loadRobots(ORIGIN);

// URLs already stored by the earlier crawls (so they are not duplicated in the index)
const have = new Set();
for (const f of fs.readdirSync(CORPUS_DIR).filter((f) => f.startsWith('groww-') && f !== OUT + '.jsonl')) {
  for (const l of fs.readFileSync(path.join(CORPUS_DIR, f), 'utf8').split('\n')) { if (l) try { have.add(JSON.parse(l).url); } catch {} }
}

function linksOf(html, base) {
  const $ = cheerio.load(html);
  const out = new Set();
  $('a[href]').each((_, a) => {
    let u; try { u = new URL($(a).attr('href'), base); } catch { return; }
    if (u.hostname !== 'groww.in') return;
    u.hash = ''; u.search = '';
    const s = u.toString().replace(/\/$/, '');
    if (u.pathname.includes('/category/')) return; // site-menu listing pages, not articles
    if (PREFIXES.some((p) => u.pathname.startsWith(p)) && robotsOk(s)) out.add(s);
  });
  return out;
}

// ---- breadth-first discovery; every fetched page is kept so articles are not downloaded twice ----
const pages = new Map(); // url -> { html, depth, parent }
let frontier = HUBS.map((u) => ({ url: u, parent: null }));
for (let d = 0; d <= DEPTH && frontier.length; d++) {
  const next = [];
  const batch = frontier.filter((f) => !pages.has(f.url)).slice(0, Math.max(0, MAX + HUBS.length - pages.size));
  await pool(batch, async ({ url, parent }) => {
    const r = await politeGet(url);
    if (r.status !== 200) { console.log(`  skip ${r.status} ${url}`); return; }
    pages.set(url, { html: r.text, depth: d, parent });
    if (d < DEPTH) for (const l of linksOf(r.text, url)) next.push({ url: l, parent: url });
  }, { concurrency: 4, delayMs: 200 });
  const seen = new Set();
  frontier = next.filter((f) => !pages.has(f.url) && !seen.has(f.url) && seen.add(f.url));
  console.log(`depth ${d}: fetched=${pages.size} next-frontier=${frontier.length}`);
}

const articles = [...pages].filter(([u]) => !HUBS.includes(u));
const fresh = articles.filter(([u]) => !have.has(u));
console.log(`discovered ${articles.length} linked pages; ${articles.length - fresh.length} already in other corpus files; ${fresh.length} new`);
if (args.dry) { for (const [u, v] of articles.slice(0, 80)) console.log(`  d${v.depth} ${have.has(u) ? '(have)' : '      '} ${u.replace(ORIGIN, '')}`); process.exit(0); }

// ---- extract + save (hubs included unless already stored) ----
const todo = [...pages].filter(([u]) => !have.has(u));
const bp = learnBoilerplate(todo.slice(0, 60).map(([, v]) => extract(v.html, SEL).text));
const sink = openSink(OUT);
let ok = 0, short = 0, bytes = 0;
for (const [url, v] of todo) {
  if (sink.done.has(url)) continue;
  const { title, description, text } = extract(v.html, SEL);
  const clean = redact(stripBoilerplate(text, bp));
  if (clean.length < 300) { short++; continue; }
  sink.write({ url, source: OUT, ...tierOf(url), title: redact(title), description: redact(description),
               text: clean, chars: clean.length, sha: sha(clean), parent: v.parent, depth: v.depth, fetched_at: new Date().toISOString() });
  ok++; bytes += clean.length;
}
sink.close();
console.log(`saved ok=${ok} tooShort=${short} textKB=${(bytes / 1e3).toFixed(0)} -> ${sink.file}`);
