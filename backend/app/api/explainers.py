from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update

from app.api.deps import DB
from app.auth import require
from app.db.models import AuditLog, Explainer, ExplainerUsage
from app.pipelines.draft_actions import User

router = APIRouter()


class RetireIn(BaseModel):
    reason: str = Field(min_length=1, max_length=300)


@router.get("/explainers")
def list_explainers(
    s: DB, status: str | None = None, _u: User = Depends(require("support"))
) -> list[dict[str, object]]:
    q = select(Explainer).order_by(Explainer.id.desc())
    if status:
        q = q.where(Explainer.status == status)
    out = []
    for e in s.scalars(q):
        used = s.scalar(select(func.count()).select_from(ExplainerUsage).where(ExplainerUsage.explainer_id == e.id))
        out.append(
            {
                "id": e.id,
                "code": e.code,
                "title": e.title,
                "status": e.status,
                "bullets": e.bullets,
                "links": e.links,
                "published_at": e.published_at,
                "times_reused": used,
            }
        )
    return out


@router.post("/explainers/{explainer_id}/retire")
def retire(explainer_id: int, body: RetireIn, s: DB, user: User = Depends(require("approver"))) -> dict[str, object]:
    """A retired explainer is never matched again by the response loop (canonical search only sees `published`)."""
    from app.privacy.types import assert_clean

    reason = assert_clean(body.reason, what="retire reason")
    res = s.execute(
        update(Explainer)
        .where(Explainer.id == explainer_id, Explainer.status == "published")
        .values(status="retired", retired_reason=reason)
        .returning(Explainer.id)
    )
    if res.first() is None:
        raise HTTPException(409, "only a published explainer can be retired")
    s.add(
        AuditLog(
            actor=user.email,
            entity="explainer",
            entity_id=explainer_id,
            action="retired",
            from_status="published",
            to_status="retired",
        )
    )
    s.commit()
    return {"id": explainer_id, "status": "retired"}
