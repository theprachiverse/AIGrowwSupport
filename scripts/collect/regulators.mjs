// Collect official regulator content (SEBI, AMFI): HTML pages + the PDFs they link to. Tier 1 (official, citable candidates).
// Usage: node scripts/collect/regulators.mjs --source sebi|amfi [--limit N] [--max-pages N]
// Output: data/corpus/<source>.jsonl (resumable). Only plain GETs of URLs robots.txt allows; a 403/530 is a stop signal, never evaded.
import * as cheerio from 'cheerio';
import { extractText, getDocumentProxy } from 'unpdf';
import { loadRobots, politeGet, politeGetBytes, extract, redact, openSink, sha, pool, learnBoilerplate, stripBoilerplate } from './lib.mjs';

const args = Object.fromEntries(process.argv.slice(2).reduce((a, x, i, arr) => (x.startsWith('--') ? [...a, [x.slice(2), arr[i + 1]]] : a), []));
const SRC = args.source;
const LIMIT = args.limit ? Number(args.limit) : Infinity;
const MAX_PAGES = Number(args['max-pages'] || 1500);
const MAX_TEXT = 1_500_000; // chars per document

// Retail-investor / mutual-fund relevance gate (SEBI publishes a lot about REITs, FPIs, market infrastructure, etc.)
const RELEVANT = /mutual[- ]?fund|investor|kyc|\bsip\b|systematic|nominat|grievance|scores|complain|demat|redemption|\bnav\b|scheme|riskometer|expense|\bamc\b|asset[- ]management|unit[- ]?holder|folio|depositor|stock[- ]?broker|distributor|advis|commission|ombudsman|\bodr\b|dispute|arbitration|dormant|inactive|unclaimed|transmission|cyber|fraud|upi|payment|risk|disclosure|mis-?selling|digilocker|e-?sign|ucc|cybersecurity|investment|etf|index fund|\bfaq/i;

// AMC (fund house) sites: every sitemap page is kept (no relevance gate), and the scheme documents (SID/KIM/SAI/factsheet/FAQ PDFs) linked from them are downloaded.
const amc = (origin, seeds, hosts, extra = {}) => ({ origin, seeds, hosts, keep: /^\//, follow: /^$/, gate: false, delayMs: 500, concurrency: 3, mode: 'amc', ...extra });
const CFG = {
  sbimf:    amc('https://www.sbimf.com',               ['/sitemap.xml'],       /(^|\.)sbimf\.com$/),
  icici:    amc('https://www.icicipruamc.com',         ['/sitemap.xml'],       /(^|\.)icicipruamc\.com$/),
  kotak:    amc('https://www.kotakmf.com',             ['/sitemap.xml'],       /(^|\.)kotakmf\.com$/),
  uti:      amc('https://www.utimf.com',               ['/sitemap-index.xml'], /(^|\.)utimf\.com$/),
  franklin: amc('https://www.franklintempletonindia.com', ['/sitemap.xml'],    /(^|\.)franklintempletonindia\.com$/),
  invesco:  amc('https://www.invescomutualfund.com',   ['/sitemap.xml'],       /(^|\.)invescomutualfund\.com$/),
  // robots.txt checked 2026-12-19: `User-agent: *` allows these (Axis disallows /cms/ and ?tag= only; the crawler honours both)
  motilal:  amc('https://www.motilaloswalmf.com',      ['/sitemap.xml'],       /(^|\.)motilaloswalmf\.com$/),
  axis:     amc('https://www.axismf.com',              ['/sitemap-index.xml'], /(^|\.)axismf\.com$/),
  mirae:    amc('https://www.miraeassetmf.co.in',      ['/sitemap.xml'],       /(^|\.)miraeassetmf\.co\.in$/),
  // investor-education / service sites: follow in-site links (BFS, capped by --max-pages), save pages + PDFs
  investorsebi: amc('https://investor.sebi.gov.in',    ['/'], /^investor\.sebi\.gov\.in$/,            { follow: /^\//, delayMs: 700 }),
  mfsahihai:    amc('https://www.mutualfundssahihai.com', ['/sitemap.xml', '/'], /(^|\.)mutualfundssahihai\.com$/, { follow: /^\// }),
  cdsl:         amc('https://www.cdslindia.com',        ['/'],                 /(^|\.)cdslindia\.com$/,           { follow: /^\//, gate: true }),
  kfintech:     amc('https://www.kfintech.com',         ['/'],                 /(^|\.)kfintech\.com$/,            { follow: /^\//, gate: true }),
  sebi: {
    hosts: /(^|\.)sebi\.gov\.in$/,
    origin: 'https://www.sebi.gov.in',
    seeds: ['/sitemap.xml', '/legal.html', '/sebiweb/home/HomeAction.do?doListing=yes&sid=1&ssid=7&smid=0'],
    // page types worth keeping (path prefixes); everything else is only used for link discovery, not saved
    keep: /^\/(legal\/(circulars|master-circulars|regulations|guidelines|rules|acts)|media\/(press-releases|public-notices)|enforcement\/informal-guidance|investors|sebiweb\/home\/HomeAction\.do\?doListing)/,
    follow: /^\/(legal|investors|media\/press-releases|sebiweb\/home\/HomeAction\.do\?doListing=yes)/,
    gate: true, // apply RELEVANT to url slug + title
    delayMs: 600, concurrency: 2,
  },
  amfi: {
    hosts: /(^|\.)amfiindia\.com$/,
    origin: 'https://www.amfiindia.com',
    seeds: ['/sitemap.xml', '/investor', '/kyc', '/distributor', '/investor/awareness-program'],
    keep: /^\/[a-z0-9\-/]*$/i,
    follow: /^\/[a-z0-9\-/]*$/i,
    gate: false,
    delayMs: 400, concurrency: 3,
  },
}[SRC];
if (!CFG) { console.error('--source sebi|amfi|sbimf|icici|kotak|uti|franklin|invesco|motilal|axis|mirae'); process.exit(1); }

const robotsOk = await loadRobots(CFG.origin);
const robotsCache = new Map([[CFG.origin, robotsOk]]);
async function allowed(url) {
  const o = new URL(url).origin;
  if (!CFG.hosts.test(new URL(url).hostname)) return false; // this source's own official hosts only
  if (!robotsCache.has(o)) robotsCache.set(o, await loadRobots(o).catch(() => () => true));
  return robotsCache.get(o)(url);
}
const abs = (href, base) => { try { const u = new URL(href, base); u.hash = ''; return u.href; } catch { return null; } };
const log = (...a) => console.log(`[${SRC}]`, ...a);

// ---------- PDF -> text ----------
async function pdfText(bytes) {
  const pdf = await getDocumentProxy(bytes);
  const { text: pages } = await extractText(pdf, { mergePages: false });
  const lineSets = pages.map((p) => p.split('\n').map((l) => l.replace(/\s+/g, ' ').trim()));
  // repeating headers/footers (same short line on >= 30% of pages) and bare page numbers are dropped
  const df = new Map();
  for (const ls of lineSets) for (const l of new Set(ls)) if (l && l.length < 120) df.set(l, (df.get(l) || 0) + 1);
  const cut = Math.max(3, Math.ceil(pages.length * 0.3));
  const drop = new Set([...df].filter(([, n]) => n >= cut).map(([l]) => l));
  const lines = lineSets.flat().filter((l) => l && !drop.has(l) && !/^(page\s*)?\d{1,4}(\s*(of|\/)\s*\d{1,4})?$/i.test(l));
  // re-flow: a line that does not end a sentence joins the next one
  let out = '', buf = '';
  for (const l of lines) {
    buf = buf ? `${buf} ${l}` : l;
    if (/[.:;?!)]$/.test(l) || /^\s*(\d+[.)]|\([a-z0-9ivx]+\)|[A-Z][A-Z .&/-]{6,})$/.test(l) || buf.length > 700) { out += buf + '\n'; buf = ''; }
  }
  return { text: (out + buf).replace(/\n{3,}/g, '\n\n').trim(), pages: pages.length };
}

// ---------- AMFI: Next.js pages carry their content as embedded RSC JSON chunks ----------
function rscStrings(html) {
  const chunks = [...html.matchAll(/self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)/g)].map((m) => { try { return JSON.parse(`"${m[1]}"`); } catch { return ''; } });
  const blob = chunks.join('');
  const out = new Set();
  for (const m of blob.matchAll(/"((?:[^"\\]|\\.){40,})"/g)) {
    let s; try { s = JSON.parse(`"${m[1]}"`); } catch { continue; }
    if (/^(https?:|\/|\$|[a-z0-9_-]+\/)/.test(s) || /className|function\(|webpack|\.css|\.js\b|font-|^\s*[{[]/.test(s)) continue;
    if (/<[a-z][^>]*>/i.test(s)) s = cheerio.load(`<div>${s}</div>`)('div').text();
    s = s.replace(/\s+/g, ' ').trim();
    if (s.length >= 40 && /[a-z]{3,}\s+[a-z]{2,}/i.test(s)) out.add(s);
  }
  return [...out];
}
function pageLinks(html, base) {
  const links = new Set();
  for (const m of html.matchAll(/(?:href=["']|["'(])((?:https?:\/\/[^"'\s)<>\\]+|\/[A-Za-z0-9_\-./%]+)\.pdf)/gi)) { const u = abs(m[1], base); if (u) links.add(u); }
  const $ = cheerio.load(html);
  $('a[href]').each((_, a) => { const u = abs($(a).attr('href'), base); if (u) links.add(u); });
  $('iframe[src]').each((_, f) => { const m = String($(f).attr('src')).match(/file=(https?:[^&'"]+\.pdf)/i); if (m) links.add(m[1]); });
  return [...links];
}

// ---------- crawl ----------
const sink = openSink(SRC);
const seenPage = new Set(), seenPdf = new Set(), queue = [];
const enqueue = (u) => { if (u && !seenPage.has(u)) { seenPage.add(u); queue.push(u); } };
let ok = 0, fail = 0, skipped = 0, bytesOut = 0, blocked = 0;

for (const s of CFG.seeds) {
  const u = CFG.origin + s;
  if (/sitemap[^/]*\.xml$/i.test(s)) {
    const todoMaps = [u], seenMaps = new Set();
    while (todoMaps.length && seenMaps.size < 30) { // follow nested sitemap indexes
      const mu = todoMaps.shift(); if (seenMaps.has(mu)) continue; seenMaps.add(mu);
      const r = await politeGet(mu, { accept: 'application/xml,text/xml' });
      if (r.status !== 200) { log(`sitemap ${mu} -> ${r.status}`); continue; }
      for (const m of r.text.matchAll(/<loc>\s*([^<\s]+)\s*<\/loc>/g)) {
        const p = m[1].trim().replace(/&amp;/g, '&').replace(':443', '');
        if (!CFG.hosts.test(new URL(p).hostname)) continue;
        if (/\.xml($|\?)/i.test(p)) todoMaps.push(p); else enqueue(p);
      }
    }
    log(`sitemaps=${seenMaps.size}: queue=${queue.length}`);
  } else enqueue(u);
}

const priority = (u) => { const p = decodeURIComponent(new URL(u).pathname + new URL(u).search); return (CFG.keep.test(p) ? 0 : 2) + (RELEVANT.test(p) ? 0 : 1); };
queue.sort((a, b) => priority(a) - priority(b));
const SKIP_PDF = /factbook|annual[-_ ]?(mf[-_ ]?)?report|group[-_ ]identification|adoption[-_ ]of[-_ ]districts|portfolio|holding|nav[-_ ]?(history|data)|financial[-_ ]?(result|statement)|unaudited|half[-_ ]?yearly|trustee[-_ ]?report|voting|proxy|brochure/i; // statistics-heavy, low support value

async function savePdf(url, ctx) {
  if (sink.done.has(url) || seenPdf.has(url)) return;
  seenPdf.add(url);
  if (!(await allowed(url)) || SKIP_PDF.test(url)) { skipped++; return; }
  const r = await politeGetBytes(url);
  if (r.status === 403 || r.status === 530) { blocked++; return; }
  if (r.status !== 200) { fail++; return; }
  try {
    const { text, pages } = await pdfText(r.bytes);
    const clean = redact(text).slice(0, MAX_TEXT);
    if (clean.length < 400) { fail++; return; } // scanned/image-only PDF: nothing extractable
    const fname = decodeURIComponent(url.split('/').pop().replace(/\.pdf$/i, '')).replace(/[-_]+/g, ' ');
    sink.write({ url, source: SRC, kind: 'pdf', tier: 1, title: redact(ctx.title || fname), description: `PDF, ${pages} pages` + (ctx.parent ? ` (linked from ${ctx.parent})` : ''),
                 text: clean, chars: clean.length, sha: sha(clean), fetched_at: new Date().toISOString(), pages });
    ok++; bytesOut += clean.length;
  } catch (e) { fail++; log('pdf fail', url, String(e.message).slice(0, 80)); }
}

const BINARY_EXT = /\.(css|js|json|png|jpe?g|gif|svg|ico|webp|mp4|webm|mp3|wav|avi|mov|mkv|zip|rar|7z|gz|exe|apk|dmg|xlsx?|docx?|pptx?|csv|woff2?|ttf|eot)($|\?)/i;
const looksBinary = (s) => (s.slice(0, 5000).match(/�|[\u0000-\u0008]/g) || []).length > 20; // decoded video/image bytes, not text
let bp = new Set();
let processed = 0;
async function handle(url) {
  if (processed >= MAX_PAGES || ok >= LIMIT) return;
  processed++;
  if (!(await allowed(url))) { skipped++; return; }
  if (/\.pdf($|\?)/i.test(url)) { await savePdf(url, {}); return; }
  if (BINARY_EXT.test(new URL(url).pathname)) { skipped++; return; }
  const r = await politeGet(url);
  if (r.status === 200 && looksBinary(r.text)) { skipped++; return; }
  if (r.status === 403 || r.status === 530) { blocked++; if (blocked >= 5) { log('repeated blocks: stopping this source (not evading)'); queue.length = 0; } return; }
  if (r.status !== 200) { fail++; return; }
  const u = new URL(r.finalUrl || url);
  const pathq = u.pathname + u.search;
  const links = pageLinks(r.text, u.href);
  for (const l of links) {
    if (/\.pdf($|\?)/i.test(l)) continue; // pdfs handled below, per page
    const lu = new URL(l);
    if (lu.origin === CFG.origin && CFG.follow.test(lu.pathname + lu.search) && !BINARY_EXT.test(lu.pathname)) enqueue(l);
  }
  const { title, description, text } = extract(r.text, { selectors: ['main', '#content', '.content', 'article', 'body'] });
  const pdfs = links.filter((l) => /\.pdf($|\?)/i.test(l) && CFG.hosts.test(new URL(l).hostname));
  const gateText = `${decodeURIComponent(pathq)} ${title}`;
  const wanted = CFG.keep.test(pathq) && (!CFG.gate || RELEVANT.test(gateText));
  if (wanted) {
    const attach = pdfs.filter((p) => CFG.mode === 'amc' || /attachdocs|\/uploads\//.test(p)).slice(0, SRC === 'sebi' ? 2 : 50);
    for (const p of attach) await savePdf(p, { title: CFG.mode === 'amc' ? '' : title, parent: SRC === 'sebi' ? url : pathq });
    if (SRC !== 'sebi' || !attach.length) { // AMFI pages are content themselves; SEBI pages only when the body is not a PDF
      const body = bp.size ? stripBoilerplate(text, bp) : text;
      const seen = new Set(body.split('\n').map((x) => x.trim()));
      const extra = SRC !== 'sebi' ? rscStrings(r.text).filter((s) => !body.includes(s) && !seen.has(s)) : [];
      const clean = redact([body, ...extra].filter(Boolean).join('\n\n').split('\n').filter((l) => !/window\.|dataLayer|gtag\(|function\s*\(/.test(l)).join('\n'));
      if (clean.length >= 300 && !sink.done.has(url)) {
        sink.write({ url, source: SRC, kind: SRC === 'sebi' ? 'regulation_page' : 'page', tier: 1, title: redact(title), description: redact(description), text: clean, chars: clean.length, sha: sha(clean), fetched_at: new Date().toISOString() });
        ok++; bytesOut += clean.length;
      } else skipped++;
    }
  }
  if (processed % 50 === 0) log(`pages=${processed} queue=${queue.length} saved=${ok} fail=${fail} skipped=${skipped} blocked=${blocked} textMB=${(bytesOut / 1e6).toFixed(2)}`);
}

// AMFI: learn the menu/footer boilerplate from the first seed pages
{
  const sample = [];
  for (const u of queue.slice(0, SRC === 'sebi' ? 30 : 12)) { const r = await politeGet(u); if (r.status === 200) sample.push(extract(r.text, { selectors: ['main', 'body'] }).text); }
  bp = learnBoilerplate(sample, 0.5);
  log(`learned ${bp.size} boilerplate lines from ${sample.length} pages`);
}

while (queue.length && processed < MAX_PAGES && ok < LIMIT) {
  const batch = queue.splice(0, 60);
  await pool(batch, handle, { concurrency: CFG.concurrency, delayMs: CFG.delayMs });
}
log(`DONE pages=${processed} saved=${ok} fail=${fail} skipped=${skipped} blocked=${blocked} textMB=${(bytesOut / 1e6).toFixed(2)}`);
sink.close();


