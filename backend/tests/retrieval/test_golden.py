"""Retrieval quality on the real index (Docs/eval.md). Skipped when data/index is absent.

Run: cd backend && uv run pytest tests/retrieval/test_golden.py -m eval   (about 2.5 minutes)
"""

import json
from pathlib import Path

import pytest

from app.retrieval.search import INDEX_DIR, LocalIndex

ROOT = Path(__file__).resolve().parents[3]
pytestmark = [
    pytest.mark.eval,
    pytest.mark.skipif(not list(INDEX_DIR.glob("*.npy")), reason="data/index not built (scripts/ml/build_index.py)"),
]
_norm = lambda s: s.lower().replace("-", " ").replace("_", " ")  # noqa: E731


def _run(path: str, k: int = 5) -> tuple[float, float]:
    qs = [json.loads(line) for line in (ROOT / path).read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    idx = LocalIndex()
    hits, mrr = 0, 0.0
    for q in qs:
        res = idx.search(q["q"], k)
        rank = next(
            (i for i, h in enumerate(res) if any(_norm(s) in _norm(h.url + " " + h.title) for s in q["any"])), None
        )
        hits += rank is not None
        mrr += 1 / (rank + 1) if rank is not None else 0
    return hits / len(qs), mrr / len(qs)


def test_seed_questions_hit_at_5():
    hit, mrr = _run("data/eval/questions.jsonl")
    assert hit >= 0.94 and mrr >= 0.88, (hit, mrr)


def test_question_bank_hit_at_5():
    hit, _ = _run("data/eval/bank_retrieval.jsonl")
    assert hit >= 0.95, hit
