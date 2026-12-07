from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import DB
from app.auth import require
from app.pipelines import draft_actions as da
from app.pipelines.draft_actions import User
from app.retrieval.sources import Allowlist

from .deps import get_allowlist

router = APIRouter()


class EditIn(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


class RejectIn(BaseModel):
    reason: str = Field(min_length=1, max_length=300)


def _view(d: object) -> dict[str, object]:
    return {k: getattr(d, k) for k in ("id", "status", "version", "body", "decided_by")}


@router.patch("/drafts/{draft_id}")
def patch_draft(
    draft_id: int,
    body: EditIn,
    s: DB,
    allow: Allowlist = Depends(get_allowlist),
    user: User = Depends(require("support")),
) -> dict[str, object]:
    try:
        d, warnings = da.edit_draft(s, draft_id, body.body, user, allow)
    except da.ActionError as exc:
        raise HTTPException(404, str(exc)) from exc  # PIILeakError -> 422 via the shared handler
    s.commit()
    return {**_view(d), "warnings": warnings}


@router.post("/drafts/{draft_id}/approve")
def approve(draft_id: int, s: DB, user: User = Depends(require("support"))) -> dict[str, object]:
    try:
        d = da.approve_draft(s, draft_id, user)
    except da.ActionError as exc:
        raise HTTPException(409, str(exc)) from exc
    s.commit()
    return _view(d)


@router.post("/drafts/{draft_id}/reject")
def reject(draft_id: int, body: RejectIn, s: DB, user: User = Depends(require("support"))) -> dict[str, object]:
    try:
        d = da.reject_draft(s, draft_id, user, body.reason)
    except da.ActionError as exc:
        raise HTTPException(409, str(exc)) from exc
    s.commit()
    return _view(d)
