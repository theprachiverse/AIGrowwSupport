// Collect Groww first-party public content from sitemaps that robots.txt allows.
// Usage: node scripts/collect/groww.mjs [--source blog|glossary|calculators|mf] [--limit N]
// Output: data/corpus/groww-<source>.jsonl  (resumable: re-running skips URLs already saved)
import { loadRobots, politeGet, extract, redact, openSink, sha, pool, learnBoilerplate, stripBoilerplate } from './lib.mjs';

const args = Object.fromEntries(process.argv.slice(2).reduce((a, x, i, arr) => (x.startsWith('--') ? [...a, [x.slice(2), arr[i + 1]]] : a), []));
const ORIGIN = 'https://groww.in';

// tier: 1 = official/citable candidates, 2 = first-party public (citable only if added to the M1 allowlist),
//       3 = marketing/editorial (never citable; context + training only)
const SOURCES = {
  glossary:    { sitemap: '/glossary-sitemap.xml',    prefix: '/p/', tier: 2, kind: 'glossary' },
  calculators: { sitemap: '/calculators-sitemap.xml', prefix: '/calculators/', tier: 2, kind: 'calculator' },
  mf:          { sitemap: '/mf-sitemap.xml',          prefix: '/mutual-funds/', tier: 2, kind: 'scheme_page' },
  blog:        { sitemap: '/blog-sitemap.xml',        prefix: '/blog/', tier: 3, kind: 'blog' },
  // official Groww help-center articles, discovered via the public support sitemap that robots.txt itself lists (never /v1/api/*)
  help:        { sitemap: '/support-sitemap.xml',     prefix: '/help',  tier: 2, kind: 'help_article', minChars: 100, concurrency: 1, delayMs: 900 }, // support answers are short by nature
};

const robotsOk = await loadRobots(ORIGIN);
const which = args.source ? [args.source] : Object.keys(SOURCES);
const limit = args.limit ? Number(args.limit) : Infinity;

for (const name of which) {
  const cfg = SOURCES[name];
  const sm = await politeGet(ORIGIN + cfg.sitemap, { accept: 'application/xml,text/xml' });
  const urls = [...sm.text.matchAll(/<loc>([^<]+)<\/loc>/g)].map((m) => m[1].trim())
    .filter((u) => u.startsWith(ORIGIN + cfg.prefix) && robotsOk(u));
  const sink = openSink(`groww-${name}`);
  const todo = urls.filter((u) => !sink.done.has(u)).slice(0, limit);
  console.log(`[${name}] sitemap=${urls.length} already=${sink.done.size} todo=${todo.length}`);
  let ok = 0, fail = 0, bytes = 0;
  const SEL = { selectors: ['#root', '#__next', 'main', 'body'] };
  // pass 1: fetch a sample to learn this source's boilerplate (menus/footers repeated on most pages)
  const cache = new Map();
  const sample = todo.slice(0, 40);
  await pool(sample, async (url) => { const r = await politeGet(url); if (r.status === 200) cache.set(url, r.text); }, { concurrency: 4, delayMs: 150 });
  const bp = learnBoilerplate([...cache.values()].map((h) => extract(h, SEL).text));
  console.log(`[${name}] learned ${bp.size} boilerplate lines from ${cache.size} sample pages`);
  await pool(todo, async (url, n) => {
    let html = cache.get(url);
    if (!html) { const r = await politeGet(url); if (r.status !== 200) { fail++; return; } html = r.text; }
    cache.delete(url);
    const { title, description, text } = extract(html, SEL);
    const clean = redact(stripBoilerplate(text, bp));
    if (clean.length < (cfg.minChars ?? 300)) { fail++; return; } // empty/JS-only shells are not useful
    const rec = { url, source: `groww-${name}`, kind: cfg.kind, tier: cfg.tier, title: redact(title), description: redact(description),
                  text: clean, chars: clean.length, sha: sha(clean), fetched_at: new Date().toISOString() };
    sink.write(rec); ok++; bytes += clean.length;
    if (n % 100 === 0) console.log(`[${name}] ${n}/${todo.length} ok=${ok} fail=${fail} textMB=${(bytes / 1e6).toFixed(2)}`);
  }, { concurrency: cfg.concurrency ?? 4, delayMs: cfg.delayMs ?? 200 });
  console.log(`[${name}] DONE ok=${ok} fail=${fail} textMB=${(bytes / 1e6).toFixed(2)}`);
  sink.close();
}
