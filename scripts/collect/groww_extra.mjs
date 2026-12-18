// Collect the extra Groww sources approved on 2026-12-18 (backlog B1 plus Groww's own AMC site and the charges pages).
// Usage: node scripts/collect/groww_extra.mjs [--source product,mfhubs,nfo,indices,ipo,pricing,growwmf] [--dry 1]
// Output: data/corpus/<out>.jsonl per source (resumable). Same rules as the other collectors: robots.txt respected,
// never /v1/api/*, a 403 is never evaded, PII redacted, every record tier-tagged. URLs already stored in any other
// corpus file are skipped (not duplicated in the index).
import fs from 'node:fs';
import path from 'node:path';
import { CORPUS_DIR, loadRobots, politeGet, extract, redact, openSink, sha, pool, learnBoilerplate, stripBoilerplate } from './lib.mjs';

const args = Object.fromEntries(process.argv.slice(2).reduce((a, x, i, arr) => (x.startsWith('--') ? [...a, [x.slice(2), arr[i + 1]]] : a), []));

// tier: 1 = official/citable, 2 = first-party public (citable only after the owner adds it to the M1 allowlist),
//       3 = marketing/editorial (never citable)
const SOURCES = {
  // B1: the 14 product pages (MTF, HUF demat, app pages, commodities, charts)
  product: { out: 'groww-product', origin: 'https://groww.in', sitemap: '/product-sitemap.xml', tier: 2, kind: 'product_page' },
  // B1: mutual-fund hubs (AMC list, categories, collections); scheme pages are already in groww-mf
  mfhubs: { out: 'groww-mf-hubs', origin: 'https://groww.in', sitemap: '/mf-collection1.xml', tier: 2, kind: 'mf_hub' },
  // B1: new fund offers. Dated: flagged time_sensitive so nothing treats them as evergreen
  nfo: { out: 'groww-nfo', origin: 'https://groww.in', sitemap: '/nfo-sitemap.xml', tier: 2, kind: 'nfo_page', extra: { time_sensitive: true } },
  // approved 2026-12-07: index hubs only (concept text; the live numbers are not support content)
  indices: { out: 'groww-indices', origin: 'https://groww.in', sitemap: '/indices-sitemap.xml', tier: 2, kind: 'index_page', extra: { time_sensitive: true } },
  // approved 2026-12-07: the IPO hub pages, not the 1,276 per-IPO pages
  ipo: { out: 'groww-ipo', origin: 'https://groww.in', urls: ['/ipo', '/ipo/closed', '/ipo/upcoming'], tier: 2, kind: 'ipo_hub', extra: { time_sensitive: true } },
  // Groww's own brokerage charges and the account-opening page. Exact URLs only (found by probing, see probe_charges.mjs).
  // /pricing/stocks serves the same page as /pricing, so only one is kept.
  pricing: { out: 'groww-pricing', origin: 'https://groww.in', urls: ['/pricing', '/open-demat-account'], tier: 2, kind: 'pricing_page', minChars: 300,
             menuEnd: 'Loan against securities and Personal loan' }, // these two pages open with the site's mega-menu: cut up to its last item
  // Groww Mutual Fund (the AMC itself). Investor-facing pages only: no distributor pages, no blog.
  growwmf: {
    out: 'growwmf', origin: 'https://growwmf.in', sitemap: '/sitemap.xml', kind: 'amc_page', minChars: 150,
    exclude: /^\/(distributor|blog|commission-structure-terms-and-conditions)(\/|$)/,
    tierOf: (p) => (p.startsWith('/investor/philosophies/') ? 3 : 1), // fund-philosophy pages are marketing; the rest is regulatory/official
  },
};

const which = args.source ? args.source.split(',') : Object.keys(SOURCES);
const SEL = { selectors: ['#root', '#__next', 'main', 'body'] };

// URLs already stored elsewhere
const have = new Set();
for (const f of fs.readdirSync(CORPUS_DIR).filter((x) => x.endsWith('.jsonl'))) {
  for (const l of fs.readFileSync(path.join(CORPUS_DIR, f), 'utf8').split('\n')) { if (l) try { have.add(JSON.parse(l).url); } catch {} }
}

const robotsByOrigin = new Map();
for (const name of which) {
  const cfg = SOURCES[name];
  if (!cfg) { console.error(`unknown source ${name}`); process.exit(1); }
  if (!robotsByOrigin.has(cfg.origin)) robotsByOrigin.set(cfg.origin, await loadRobots(cfg.origin));
  const robotsOk = robotsByOrigin.get(cfg.origin);

  let urls;
  if (cfg.urls) urls = cfg.urls.map((p) => cfg.origin + p);
  else {
    const sm = await politeGet(cfg.origin + cfg.sitemap, { accept: 'application/xml,text/xml' });
    urls = [...sm.text.matchAll(/<loc>([^<]+)<\/loc>/g)].map((m) => m[1].trim().replace(/\/$/, '') || m[1].trim());
  }
  urls = [...new Set(urls)].filter((u) => u.startsWith(cfg.origin) && (!cfg.exclude || !cfg.exclude.test(new URL(u).pathname)));
  const blocked = urls.filter((u) => !robotsOk(u));
  urls = urls.filter((u) => robotsOk(u));
  const sink = openSink(cfg.out);
  const todo = urls.filter((u) => !sink.done.has(u) && !(have.has(u) && !sink.done.has(u)));
  console.log(`[${name}] listed=${urls.length} robots-blocked=${blocked.length} already-elsewhere=${urls.filter((u) => have.has(u) && !sink.done.has(u)).length} todo=${todo.length}`);
  if (args.dry) { todo.forEach((u) => console.log('   ' + u)); sink.close(); continue; }

  const pages = new Map();
  const fails = [];
  await pool(todo, async (url) => {
    const r = await politeGet(url);
    if (r.status === 200) pages.set(url, r.text); else fails.push(`${r.status} ${url}`);
  }, { concurrency: 3, delayMs: 300 });
  // boilerplate (menus, footers) is learned per source from the pages themselves; skipped for tiny sources where it would eat real text
  const texts = [...pages.values()].map((h) => extract(h, SEL).text);
  const bp = texts.length >= 8 ? learnBoilerplate(texts) : new Set();
  let ok = 0, short = 0, bytes = 0;
  const seenSha = new Set();
  for (const [url, html] of pages) {
    const { title, description, text } = extract(html, SEL);
    let body = text;
    if (cfg.menuEnd) { // drop a leading site menu that ends with a known last item (only if it is near the top of the page)
      const i = body.indexOf(cfg.menuEnd);
      if (i >= 0 && i < 4000) body = body.slice(i + cfg.menuEnd.length).replace(/^\s*(Stocks|Futures & Options|Mutual Funds|US Stocks)\s*$/gm, '').trim();
    }
    const clean = redact(stripBoilerplate(body, bp));
    if (clean.length < (cfg.minChars ?? 300)) { short++; continue; }
    const h = sha(clean);
    if (seenSha.has(h)) { short++; continue; } // identical page served at two URLs
    seenSha.add(h);
    have.add(url); // a later source in this run must not save the same URL again
    const tier = cfg.tierOf ? cfg.tierOf(new URL(url).pathname) : cfg.tier;
    sink.write({ url, source: cfg.out, kind: cfg.kind, tier, title: redact(title), description: redact(description), text: clean,
                 chars: clean.length, sha: h, ...(cfg.extra ?? {}), fetched_at: new Date().toISOString() });
    ok++; bytes += clean.length;
  }
  sink.close();
  console.log(`[${name}] DONE saved=${ok} tooShortOrDuplicate=${short} failed=${fails.length} textKB=${(bytes / 1e3).toFixed(0)}`);
  fails.slice(0, 8).forEach((f) => console.log('   fail ' + f));
}
