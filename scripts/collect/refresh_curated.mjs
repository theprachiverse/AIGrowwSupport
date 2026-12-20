// Re-verify the promoted tier-1 pages against the live site and stamp the date they were really checked.
// Usage: node scripts/collect/refresh_curated.mjs [--dry 1]
// For each tier-1 URL in data/promote.json: fetch it (robots-aware, polite), and check that every substantial line of the stored
// text still appears on the live page. All present -> `fetched_at` becomes now. Anything missing -> the page is reported as
// CHANGED and left untouched, so a changed fee table is never stamped as current. Needs a person to re-collect those pages.
import fs from 'node:fs';
import path from 'node:path';
import { ROOT, CORPUS_DIR, loadRobots, politeGet, extract } from './lib.mjs';

const args = Object.fromEntries(process.argv.slice(2).reduce((a, x, i, arr) => (x.startsWith('--') ? [...a, [x.slice(2), arr[i + 1]]] : a), []));
const cfg = JSON.parse(fs.readFileSync(path.join(ROOT, 'data', 'promote.json'), 'utf8').replace(/^\uFEFF/, ''));
const urls = cfg.promote.filter((p) => p.tier === 1).map((p) => p.url);
const file = path.join(CORPUS_DIR, 'groww-curated.jsonl');
const docs = fs.readFileSync(file, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l));
const norm = (s) => s.replace(/\s+/g, ' ').trim().toLowerCase();
const robotsOk = await loadRobots('https://groww.in');
const report = [];
for (const url of urls) {
  const doc = docs.find((d) => d.url === url);
  if (!doc) { report.push({ url, result: 'NOT IN CORPUS' }); continue; }
  if (!robotsOk(url)) { report.push({ url, result: 'BLOCKED BY ROBOTS' }); continue; }
  const r = await politeGet(url);
  if (r.status !== 200) { report.push({ url, result: `HTTP ${r.status}` }); continue; }
  const live = norm(extract(r.text, { selectors: ['#root', '#__next', 'main', 'body'] }).text);
  const lines = doc.text.split('\n').map(norm).filter((l) => l.length >= 30 && !l.startsWith('##'));
  const missing = lines.filter((l) => !live.includes(l));
  if (missing.length === 0) {
    if (!args.dry) doc.fetched_at = new Date().toISOString();
    report.push({ url, result: 'VERIFIED', lines: lines.length });
  } else {
    report.push({ url, result: 'CHANGED', missing: missing.slice(0, 3).map((m) => m.slice(0, 90)), of: lines.length });
  }
}
if (!args.dry) fs.writeFileSync(file, docs.map((d) => JSON.stringify(d)).join('\n') + '\n');
for (const r of report) console.log(JSON.stringify(r));
