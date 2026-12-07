from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select

from app.api.deps import DB
from app.auth import require
from app.db.models import Chunk, Claim, Source
from app.pipelines.draft_actions import User

router = APIRouter()


@router.get("/sources")
def sources(s: DB, _u: User = Depends(require("support"))) -> list[dict[str, object]]:
    rows = s.scalars(select(Source).order_by(Source.publisher, Source.title)).all()
    return [
        {
            "id": r.id,
            "url": r.url,
            "title": r.title,
            "publisher": r.publisher,
            "kind": r.kind,
            "volatility": r.volatility,
            "m1_status": r.m1_status,
        }
        for r in rows
    ]


@router.get("/claims")
def claims(
    s: DB, draft_id: int | None = None, explainer_id: int | None = None, _u: User = Depends(require("support"))
) -> list[dict[str, object]]:
    if (draft_id is None) == (explainer_id is None):
        raise HTTPException(422, "give exactly one of draft_id or explainer_id")
    q = (
        select(Claim).where(Claim.draft_id == draft_id)
        if draft_id is not None
        else select(Claim).where(Claim.explainer_id == explainer_id)
    )
    out = []
    for c in s.scalars(q.order_by(Claim.id)):
        ch = s.get(Chunk, c.chunk_id)
        src = s.get(Source, ch.source_id) if ch else None
        out.append({"id": c.id, "text": c.text, "chunk_id": c.chunk_id, "chunk_text": ch.text if ch else None,
                    "source_url": src.url if src else None, "source_title": src.title if src else None, "as_of": ch.as_of if ch else None})  # fmt: skip
    return out
