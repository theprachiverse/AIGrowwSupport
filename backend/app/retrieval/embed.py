"""fastembed wrapper: bge-small-en-v1.5 (384-dim, L2-normalised, so dot product = cosine)."""

import os
import sys
from functools import lru_cache
from typing import Any

MODEL_NAME = "BAAI/bge-small-en-v1.5"
RERANK_MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "  # bge query instruction


def _windows_dll_fix() -> None:
    """onnxruntime needs the venv-local MSVC runtime DLLs on Windows (`msvc-runtime` package). No-op elsewhere."""
    if sys.platform == "win32":  # not os.name: mypy only narrows on sys.platform, and add_dll_directory is Windows-only
        for d in (sys.prefix, os.path.join(sys.prefix, "Scripts")):
            if os.path.isdir(d):
                os.add_dll_directory(d)


@lru_cache(maxsize=1)
def _model() -> Any:
    _windows_dll_fix()
    from fastembed import TextEmbedding

    return TextEmbedding(MODEL_NAME)


@lru_cache(maxsize=1)
def _reranker() -> Any:
    _windows_dll_fix()
    from fastembed.rerank.cross_encoder import TextCrossEncoder

    return TextCrossEncoder(RERANK_MODEL)


def embed_passages(texts: list[str], batch_size: int = 64) -> list[list[float]]:
    return [v.tolist() for v in _model().embed(texts, batch_size=batch_size)]


@lru_cache(maxsize=512)
def _embed_query(text: str) -> tuple[float, ...]:
    return tuple(next(iter(_model().embed([QUERY_PREFIX + text]))).tolist())


def embed_query(text: str) -> list[float]:
    """Cached: the canonical-explainer lookup and the corpus search embed the same question."""
    return list(_embed_query(text))


def rerank(query: str, passages: list[str]) -> list[float]:
    """Cross-encoder relevance scores (higher is better), one per passage."""
    return [float(s) for s in _reranker().rerank(query, passages)]
