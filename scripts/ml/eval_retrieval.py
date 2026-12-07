"""Retrieval eval: hit@k = any of the top-k citable URLs/titles contains one of the expected substrings.
A coarse proxy (substring match, not human judgement) - use it to compare index/config changes, not as a final score.
Usage: uv run --python 3.12 python scripts/ml/eval_retrieval.py [-k 5] [--max-tier 2] [--show-misses]"""
import winenv  # noqa: F401
import argparse, json
from search import Retriever

ap = argparse.ArgumentParser(); ap.add_argument("-k", type=int, default=5); ap.add_argument("--max-tier", type=int, default=2)
ap.add_argument("--show-misses", action="store_true"); ap.add_argument("--file"); ap.add_argument("--no-rerank", action="store_true"); a = ap.parse_args()
qs = [json.loads(l) for l in open(a.file or "data/eval/questions.jsonl", encoding="utf-8-sig") if l.strip()]
r = Retriever(a.max_tier)
print(f"index: {len(r.meta)} chunks, sources: {sorted({m['source'] for m in r.meta})}")
hits, mrr, lenient = 0, 0.0, 0
for q in qs:
    res = r.search(q["q"], a.k, rerank=not a.no_rerank)
    rank = next((i for i, h in enumerate(res) if any(s.replace("-", " ").replace("_", " ") in (h["url"] + " " + h["title"]).lower().replace("-", " ").replace("_", " ") for s in q["any"])), None)
    hits += rank is not None; mrr += 1 / (rank + 1) if rank is not None else 0
    norm = lambda s: s.lower().replace("-", " ").replace("_", " ")
    # lenient: the retrieved chunk TEXT mentions the expected term (SEBI PDF titles say nothing about what is inside)
    if rank is not None or any(any(norm(s) in norm(h["text"]) for s in q["any"]) for h in res): lenient += 1
    if rank is None and a.show_misses:
        print(f'\nMISS: {q["q"]}'); [print(f'   T{h["tier"]} {h["title"][:70]}  {h["url"][-60:]}') for h in res[:3]]
print(f"\nstrict  hit@{a.k} (url/title) = {hits}/{len(qs)} = {hits/len(qs):.0%}   MRR = {mrr/len(qs):.3f}")
print(f"lenient hit@{a.k} (+chunk text) = {lenient}/{len(qs)} = {lenient/len(qs):.0%}")


