"""Make sure a retrieved chunk (and its source) exists in the database, so claims and canonical bullets can reference it.

With the local numpy index the corpus is not loaded into `chunks`; this copies just the chunks that get cited.
"""

import hashlib
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Chunk, Source

from .search import Hit

_PUBLISHERS = (
    ("sebi.gov.in", "SEBI"),
    ("amfiindia.com", "AMFI"),
    ("mutualfundssahihai.com", "AMFI"),
    ("groww.in", "GROWW"),
)


def source_id_for(url: str) -> str:
    return "src-" + hashlib.sha256(url.encode()).hexdigest()[:10]


def ensure_chunk(session: Session, hit: Hit, vector: list[float]) -> str:
    existing = session.scalars(select(Source).where(Source.url == hit.url)).first()
    sid = existing.id if existing else source_id_for(hit.url)
    if existing is None:
        host = (urlsplit(hit.url).hostname or "").lower()
        publisher = next((p for h, p in _PUBLISHERS if host.endswith(h)), "AMC")
        session.add(
            Source(
                id=sid, url=hit.url, title=hit.title[:300], publisher=publisher,
                kind="corpus", format="pdf" if hit.url.lower().endswith(".pdf") else "html",
                refresh_mode="manual", volatility="stable", m1_status="to_confirm",
            )
        )  # fmt: skip
        session.flush()
    if session.get(Chunk, hit.chunk_id) is None:
        session.add(
            Chunk(
                id=hit.chunk_id, source_id=sid, section=hit.title[:200], page=hit.page, text=hit.text,
                content_hash=hashlib.sha256(hit.text.encode()).hexdigest(), as_of=hit.as_of, embedding=vector,
            )
        )  # fmt: skip
        session.flush()
    return sid


def vector_of(store: Any, hit: Hit) -> list[float]:
    return [float(x) for x in store.vector(hit.chunk_id)]
