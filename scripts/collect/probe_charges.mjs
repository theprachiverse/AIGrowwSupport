// Find Groww's public charges/pricing pages: probe likely URLs and scan sitemaps for fee-related paths (robots-aware).
import { loadRobots, politeGet, extract } from './lib.mjs';
const ORIGIN = 'https://groww.in';
const ok = await loadRobots(ORIGIN);
const cands = ['/pricing', '/charges', '/brokerage-charges', '/groww-charges', '/pricing/stocks', '/charges-and-fees', '/fees', '/brokerage',
  '/stocks/brokerage-calculator', '/calculators/brokerage-calculator', '/stocks/margin-trading-facility', '/open-demat-account', '/demat-account-charges',
  '/ipo', '/ipo/closed', '/mutual-funds', '/mutual-funds/category', '/etfs', '/gold-rates', '/groww-pay', '/p/groww-charges', '/trust-and-safety'];
for (const p of cands) {
  const u = ORIGIN + p;
  if (!ok(u)) { console.log('ROBOTS-BLOCKED', p); continue; }
  const r = await politeGet(u);
  const t = r.status === 200 ? extract(r.text, { selectors: ['#root', '#__next', 'main', 'body'] }) : null;
  console.log(String(r.status).padEnd(4), p.padEnd(40), r.finalUrl && r.finalUrl !== u ? '-> ' + r.finalUrl.replace(ORIGIN, '') : '', t ? `${t.text.length} chars | ${t.title.slice(0, 70)}` : '');
}
console.log('--- sitemap scan for fee-related paths');
for (const sm of ['/sitemap.xml', '/product-sitemap.xml', '/support-sitemap.xml', '/indices-sitemap.xml', '/etfs-sitemap.xml']) {
  const r = await politeGet(ORIGIN + sm, { accept: 'application/xml,text/xml' });
  const locs = [...r.text.matchAll(/<loc>([^<]+)<\/loc>/g)].map((m) => m[1]);
  const hit = locs.filter((u) => /charge|pricing|brokerage|fee|tariff/i.test(u));
  console.log(sm, 'urls=' + locs.length, 'fee-like=' + hit.length, hit.slice(0, 15).join('\n   '));
}
