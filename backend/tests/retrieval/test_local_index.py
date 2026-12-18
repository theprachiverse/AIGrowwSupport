"""Phase 3: LocalIndex mechanics on a tiny synthetic index (no model download; embeddings are faked)."""

import json
from datetime import date

import numpy as np
import pytest

from app.retrieval import embed, search
from app.retrieval.search import LocalIndex

DIM = 384


def _vec(i: int) -> np.ndarray:
    v = np.zeros(DIM, dtype=np.float32)
    v[i] = 1.0
    return v


@pytest.fixture
def index(tmp_path, monkeypatch):
    rows = [
        ("https://groww.in/help/exit-load", "What is exit load?", "Exit load is a fee when you redeem units early.", 2, "help_article", 0),
        ("https://www.amfiindia.com/nav", "What is NAV?", "NAV is the net asset value per unit of a scheme.", 1, "page", 1),
        ("https://x.com/kim.pdf", "KIM scheme", "Exit load details and many other scheme words for the kim document.", 1, "pdf", 2),
        ("https://blog.example/post", "Blog on exit load", "Exit load explained in a third party blog post.", 3, "blog", 3),
        ("https://www.sebi.gov.in/alt", "Alternative investment funds", "AIF rules for exit load and similar.", 1, "pdf", 4),
    ]  # fmt: skip
    meta = [
        {"url": u, "title": t, "text": x, "tier": tier, "kind": k, "source": "sebi" if "sebi" in u else "s", "chunk": 0}
        for u, t, x, tier, k, _ in rows
    ]
    np.save(tmp_path / "s.npy", np.stack([_vec(r[5]) for r in rows]))
    (tmp_path / "s.meta.jsonl").write_text("\n".join(json.dumps(m) for m in meta), encoding="utf-8")
    monkeypatch.setattr(embed, "embed_query", lambda q: _vec(0 if "exit" in q else 1).tolist())
    monkeypatch.setattr(embed, "rerank", lambda q, texts: [float(len(t) % 7) for t in texts])
    return tmp_path


def test_tier_filter_excludes_non_citable_and_offtopic(index):
    idx = LocalIndex(max_tier=2, index_dir=index)
    urls = {m["url"] for m in idx.meta}
    assert "https://blog.example/post" not in urls  # tier 3 is never searchable as citable
    assert "https://www.sebi.gov.in/alt" not in urls  # OFFTOPIC title on a sebi source
    assert len(idx.meta) == 3


def test_dense_and_lexical_fusion_returns_the_exit_load_page_first_without_rerank(index):
    hits = LocalIndex(index_dir=index).search("what is exit load", k=3, do_rerank=False)
    assert hits[0].url == "https://groww.in/help/exit-load"
    assert hits[0].citable and {"dense", "bm25", "rrf"} <= set(hits[0].scores)
    assert len({h.url for h in hits}) == len(hits)  # one hit per URL


def test_pdf_penalty_applies_unless_the_query_asks_for_a_document(index, monkeypatch):
    monkeypatch.setattr(embed, "rerank", lambda q, texts: [5.0 if "kim document" in t else 4.0 for t in texts])
    idx = LocalIndex(index_dir=index)
    assert idx.search("exit load", k=3)[0].kind != "pdf"
    assert idx.search("exit load kim document", k=3)[0].kind == "pdf"


def test_empty_index_dir_is_a_clear_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        LocalIndex(index_dir=tmp_path)


def test_hit_chunk_ids_are_deterministic(index):
    a = LocalIndex(index_dir=index).search("exit load", k=1, do_rerank=False)[0].chunk_id
    b = LocalIndex(index_dir=index).search("exit load", k=1, do_rerank=False)[0].chunk_id
    assert a == b and a.count(":") >= 3
    assert search.PDF_PENALTY > 0


# ---- sparse BM25, query cache, production bundle -------------------------------------------------------------------
def test_sparse_bm25_matches_a_reference_okapi_implementation():
    import math

    from app.retrieval.bm25 import SparseBM25

    docs = [
        d.split()
        for d in ["exit load fee", "nav of the scheme", "exit load exit load details", "the the the", "kyc rules"]
    ]
    k1, b, eps = 1.5, 0.75, 0.25
    n, avgdl = len(docs), sum(map(len, docs)) / len(docs)
    df: dict[str, int] = {}
    for d in docs:
        for w in set(d):
            df[w] = df.get(w, 0) + 1
    idf = {w: math.log((n - f + 0.5) / (f + 0.5)) for w, f in df.items()}
    floor = eps * (sum(idf.values()) / len(idf))
    idf = {w: (v if v >= 0 else floor) for w, v in idf.items()}

    def ref(q: list[str]) -> list[float]:
        return [
            sum(
                idf[w] * d.count(w) * (k1 + 1) / (d.count(w) + k1 * (1 - b + b * len(d) / avgdl)) for w in q if w in idf
            )
            for d in docs
        ]

    bm = SparseBM25(iter(docs))  # a generator works too
    for q in (["exit", "load"], ["the"], ["exit", "exit"], ["unknownterm"], []):
        assert bm.get_scores(q) == pytest.approx(ref(q), abs=1e-5)


def test_repeated_searches_are_served_from_cache(index, monkeypatch):
    calls = []
    monkeypatch.setattr(embed, "embed_query", lambda q: calls.append(q) or _vec(0).tolist())
    idx = LocalIndex(index_dir=index)
    a = idx.search("exit load", k=2, do_rerank=False)
    b = idx.search("exit load", k=2, do_rerank=False)
    assert calls == ["exit load"] and [h.chunk_id for h in a] == [h.chunk_id for h in b]
    b.clear()  # callers may mutate their copy without poisoning the cache
    assert len(idx.search("exit load", k=2, do_rerank=False)) == 2


def test_production_bundle_is_smaller_keeps_ranking_and_carries_as_of(index, tmp_path, monkeypatch):
    import gzip
    import os

    from app.scripts.build_prod_index import build

    os.utime(index / "s.npy", (1_000_000_000, 1_000_000_000))  # the day the source was indexed: 2001-09-09
    out = tmp_path / "bundle"
    stats = build(index, out, max_tier=1)
    assert stats["chunks"] == 2  # tier-1 only, off-topic SEBI title dropped
    assert (out / "index.npy").exists() and (out / "index.meta.jsonl.gz").exists()
    with gzip.open(out / "index.meta.jsonl.gz", "rt", encoding="utf-8") as f:
        assert all("as_of" in json.loads(line) for line in f)
    for f in out.iterdir():  # a copy / git checkout / docker COPY resets mtimes: the footer date must survive it
        os.utime(f, None)
    full = LocalIndex(max_tier=1, index_dir=index).search("what is nav", k=2, do_rerank=False)
    bundle = LocalIndex(max_tier=1, index_dir=out).search("what is nav", k=2, do_rerank=False)
    assert [h.url for h in bundle] == [h.url for h in full]
    assert bundle[0].as_of == date(2001, 9, 9)
