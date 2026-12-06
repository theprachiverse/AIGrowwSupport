// Corpus size report. Usage: node scripts/collect/stats.mjs [--preview]
import fs from 'node:fs';
import path from 'node:path';
import { CORPUS_DIR } from './lib.mjs';

const preview = process.argv.includes('--preview');
let totalBytes = 0, totalDocs = 0;
const rows = [];
for (const f of fs.readdirSync(CORPUS_DIR).filter((x) => x.endsWith('.jsonl')).sort()) {
  const p = path.join(CORPUS_DIR, f);
  const docs = fs.readFileSync(p, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l));
  const chars = docs.reduce((a, d) => a + (d.chars || d.text.length), 0);
  totalBytes += fs.statSync(p).size; totalDocs += docs.length;
  rows.push({ file: f, tier: docs[0]?.tier ?? '-', docs: docs.length, textMB: +(chars / 1e6).toFixed(2), fileMB: +(fs.statSync(p).size / 1e6).toFixed(2), avgChars: Math.round(chars / Math.max(1, docs.length)) });
  if (preview && docs.length) { const d = docs[Math.min(5, docs.length - 1)]; console.log(`\n--- ${f}: ${d.url}\n${d.text.slice(0, 500).replace(/\n/g, ' ⏎ ')}`); }
}
console.table(rows);
console.log(`TOTAL: ${totalDocs} docs, ${(totalBytes / 1e6).toFixed(2)} MB on disk (target 100-150 MB)`);
