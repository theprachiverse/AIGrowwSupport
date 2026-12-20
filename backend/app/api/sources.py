from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select

from app.api.deps import DB
from app.auth import require
from app.db.models import Chunk, Claim, Explainer, Source
from app.pipelines.draft_actions import User

router = APIRouter()


def _iso(v: date | datetime | None) -> str | None:
    return v.isoformat() if v else None


@router.get("/sources")
def sources(s: DB, _u: User = Depends(require("support"))) -> list[dict[str, object]]:
    rows = s.scalars(select(Source).order_by(Source.publisher, Source.title)).all()
    # "last checked": the source's own timestamp when something recorded one, else the newest date its chunks were indexed
    newest = dict(s.execute(select(Chunk.source_id, func.max(Chunk.as_of)).group_by(Chunk.source_id)).all())
    return [
        {
            "id": r.id,
            "url": r.url,
            "title": r.title,
            "publisher": r.publisher,
            "kind": r.kind,
            "volatility": r.volatility,
            "m1_status": r.m1_status,
            "refresh_mode": r.refresh_mode,
            "format": r.format,
            "last_checked_at": _iso(r.last_checked_at or newest.get(r.id)),
        }
        for r in rows
    ]


@router.get("/claims")
def claims(
    s: DB, draft_id: int | None = None, explainer_id: int | None = None, _u: User = Depends(require("support"))
) -> list[dict[str, object]]:
    if (draft_id is None) == (explainer_id is None):
        raise HTTPException(422, "give exactly one of draft_id or explainer_id")
    if explainer_id is not None:
        return _explainer_sources(s, explainer_id)
    out = []
    for c in s.scalars(select(Claim).where(Claim.draft_id == draft_id).order_by(Claim.id)):
        ch = s.get(Chunk, c.chunk_id)
        src = s.get(Source, ch.source_id) if ch else None
        out.append({"id": c.id, "text": c.text, "chunk_id": c.chunk_id, "chunk_text": ch.text if ch else None,
                    "source_url": src.url if src else None, "source_title": src.title if src else None, "as_of": ch.as_of if ch else None})  # fmt: skip
    return out


def _explainer_sources(s: DB, explainer_id: int) -> list[dict[str, object]]:
    """An explainer's source details come from its own saved bullets. Nothing writes explainer rows into `claims` (only the
    response loop writes them, for drafts), so reading that table always gave an empty list. Each bullet already carries the
    chunk it was written from; a bullet whose chunk is gone falls back to its source."""
    ex = s.get(Explainer, explainer_id)
    if ex is None:
        raise HTTPException(404, "explainer not found")
    out: list[dict[str, object]] = []
    for i, b in enumerate(ex.bullets or [], 1):
        ch = s.get(Chunk, b.get("chunk_id")) if b.get("chunk_id") else None
        src = s.get(Source, ch.source_id if ch else b.get("source_id")) if (ch or b.get("source_id")) else None
        out.append({"id": i, "text": b.get("text"), "chunk_id": b.get("chunk_id"), "chunk_text": ch.text if ch else None,
                    "source_url": src.url if src else None, "source_title": src.title if src else None, "as_of": ch.as_of if ch else None})  # fmt: skip
    return out
