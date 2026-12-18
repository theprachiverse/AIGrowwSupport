// Promote specific, hand-approved pages (tier 2 by default; an entry may set "tier": 1 to make it citable) by EXACT URL. Never whole sources.
// Usage: node scripts/collect/promote.mjs   (reads data/promote.json; idempotent)
// Output: data/corpus/groww-curated.jsonl (tier 2 copies; originals stay in their source file at their old tier)
import fs from 'node:fs';
import path from 'node:path';
import { ROOT, CORPUS_DIR } from './lib.mjs';

const cfg = JSON.parse(fs.readFileSync(path.join(ROOT, 'data', 'promote.json'), 'utf8').replace(/^﻿/, ''));
const out = path.join(CORPUS_DIR, 'groww-curated.jsonl');
const have = new Set(fs.existsSync(out) ? fs.readFileSync(out, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l).url) : []);
const want = new Map(cfg.promote.map((p) => [p.url, p]));
let n = 0;
for (const f of fs.readdirSync(CORPUS_DIR).filter((x) => x.endsWith('.jsonl') && x !== 'groww-curated.jsonl')) {
  for (const line of fs.readFileSync(path.join(CORPUS_DIR, f), 'utf8').split('\n')) {
    if (!line) continue;
    const d = JSON.parse(line);
    const p = want.get(d.url);
    if (!p || have.has(d.url)) continue;
    fs.appendFileSync(out, JSON.stringify({ ...d, source: 'groww-curated', kind: p.kind || 'curated_guide', tier: p.tier ?? 2, promoted_from: { source: d.source, tier: d.tier },
      promotion_reason: p.reason, promoted_at: new Date().toISOString() }) + '\n');
    have.add(d.url); n++; console.log(`promoted: ${d.url} (${d.chars} chars, was tier ${d.tier})`);
  }
}
for (const u of want.keys()) if (!have.has(u)) console.log(`NOT FOUND in corpus: ${u}`);
console.log(`done: ${n} new, ${have.size} total in groww-curated`);
