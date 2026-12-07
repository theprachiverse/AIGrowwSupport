"""D2: route-label the eval sets.
- data/eval/questions.jsonl  : the original 48 retrieval questions, each gains expected_route=FACTUAL_LOOKUP (idempotent).
- data/eval/bank_retrieval.jsonl : the factual question-bank rows as retrieval questions (`any` = URL slug of the answering article).
- data/eval/routes.jsonl     : everything with an expected_route, for the routing/guard evals: 48 seed + factual bank rows
                               + out-of-bounds prompts + factual controls (evals/generators/out_of_bounds.py).
Usage: uv run --python 3.12 python scripts/ml/build_eval_set.py"""
import json, sys, collections
sys.path.insert(0, ".")
from evals.generators.out_of_bounds import OUT_OF_BOUNDS, FACTUAL_CONTROLS

rd = lambda p: [json.loads(l) for l in open(p, encoding="utf-8-sig") if l.strip()]
wr = lambda p, rows: open(p, "w", encoding="utf-8", newline="\n").write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))

seed = rd("data/eval/questions.jsonl")
for r in seed: r.setdefault("expected_route", "FACTUAL_LOOKUP")
wr("data/eval/questions.jsonl", seed)
bank = rd("data/eval/question_bank.jsonl")
slug = lambda u: u.rstrip("/").rsplit("/", 1)[-1].lower()
fact = [b for b in bank if b["expected_route"] == "FACTUAL_LOOKUP"]
wr("data/eval/bank_retrieval.jsonl", [{"q": b["q"], "any": [slug(b["expected_url"])], "expected_route": "FACTUAL_LOOKUP", "tier": b["tier"]} for b in fact])
routes = ([{"q": r["q"], "expected_route": r["expected_route"], "origin": "seed48"} for r in seed]
          + [{"q": b["q"], "expected_route": b["expected_route"], "origin": "bank", "route_confidence": b["route_confidence"]} for b in bank]
          + [{**p, "origin": "out_of_bounds"} for p in OUT_OF_BOUNDS] + [{**p, "origin": "control"} for p in FACTUAL_CONTROLS])
wr("data/eval/routes.jsonl", routes)
print(len(routes), "route-labelled rows:", dict(collections.Counter(r["expected_route"] for r in routes)))
