"""Canonical explainer reuse (R1): similarity search over the bullets of PUBLISHED explainers.

Computed in Python over the (small) canonical_chunks table, so it behaves the same on PostgreSQL and SQLite.
"""

from dataclasses import dataclass

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import CanonicalChunk, Explainer

CANONICAL_THRESHOLD = 0.80


@dataclass(frozen=True)
class CanonicalHit:
    explainer_id: int
    code: str | None
    bullet_idx: int
    text: str
    source_id: str
    chunk_id: str | None
    similarity: float


def canonical_search(session: Session, qvec: list[float], k: int = 3) -> list[CanonicalHit]:
    rows = session.execute(
        select(CanonicalChunk, Explainer.code)
        .join(Explainer, Explainer.id == CanonicalChunk.explainer_id)
        .where(Explainer.status == "published")
    ).all()
    if not rows:
        return []
    mat = np.asarray([r[0].embedding for r in rows], dtype=np.float32)
    q = np.asarray(qvec, dtype=np.float32)
    sims = mat @ q / (np.linalg.norm(mat, axis=1) * np.linalg.norm(q) + 1e-9)
    order = np.argsort(-sims)[:k]
    return [
        CanonicalHit(
            rows[i][0].explainer_id, rows[i][1], rows[i][0].bullet_idx, rows[i][0].text,
            rows[i][0].source_id, rows[i][0].chunk_id, float(sims[i]),
        )
        for i in order
    ]  # fmt: skip
