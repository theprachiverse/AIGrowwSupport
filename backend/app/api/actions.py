"""Approval-gate endpoints. Every route takes ONE action id; approving needs the hash the reviewer saw (impl 11)."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, update

from app.api.deps import DB
from app.approvals import actions
from app.approvals.errors import Conflict
from app.auth import require
from app.db.models import AuditLog, PendingAction, WeeklyRun
from app.pipelines.draft_actions import User
from app.privacy.detectors import find_pii
from app.privacy.normalize import normalize

router = APIRouter()
MAX_WORDS = 250


class ApproveIn(BaseModel):
    payload_hash: str = Field(min_length=64, max_length=64)


class VerifiedIn(BaseModel):
    outcome: Literal["executed", "not_executed"]


def _text_of(a: PendingAction) -> str:
    p = a.payload
    return str(p.get("text") or p.get("body") or "") if isinstance(p, dict) else ""


def _validators(a: PendingAction) -> list[dict[str, object]]:
    text = _text_of(a)
    out: list[dict[str, object]] = [
        {
            "name": "payload_hash_matches",
            "passed": a.payload_hash == actions.action_hash(a.type, a.target, a.payload),
            "detail": "",
        }
    ]
    if text:
        n = len(text.split())
        out += [
            {"name": "no_pii", "passed": not find_pii(normalize(text)), "detail": ""},
            {"name": "ref_marker", "passed": f"ref: A-{a.id}" in text, "detail": f"ref: A-{a.id}"},
        ]
        if a.type in ("GDOC_APPEND_PULSE", "GMAIL_DRAFT_PULSE"):
            out.append(
                {
                    "name": f"max_words({MAX_WORDS})",
                    "passed": n <= MAX_WORDS + 40,
                    "detail": f"{n} words incl. explainer/ref",
                }
            )
    return out


def _view(s: DB, a: PendingAction) -> dict[str, object]:
    run = s.get(WeeklyRun, a.weekly_run_id) if a.weekly_run_id else None
    kind = {
        "GDOC_APPEND_PULSE": "google_doc",
        "GDOC_APPEND_EXPLAINER": "google_doc",
        "GMAIL_DRAFT_PULSE": "gmail_draft",
    }.get(a.type, "internal")
    return {
        "id": a.id, "type": a.type, "status": a.status, "error": a.error, "external_ref": a.external_ref,
        "weekly_run": {"iso_year": run.iso_year, "iso_week": run.iso_week} if run else None,
        "destination": {"kind": kind, "heading": a.target.get("heading") or a.target.get("subject") or a.target.get("ref")},
        "payload_preview": _text_of(a) or str(a.payload), "payload_hash": a.payload_hash, "validators": _validators(a),
        "approved_by": a.approved_by,
    }  # fmt: skip


@router.get("/actions")
def list_actions(
    s: DB, status: str = "awaiting_approval", _u: User = Depends(require("support"))
) -> list[dict[str, object]]:
    rows = s.scalars(select(PendingAction).where(PendingAction.status == status).order_by(PendingAction.id)).all()
    return [_view(s, a) for a in rows]


def _conflict(exc: Conflict) -> HTTPException:
    return HTTPException(409, str(exc))


@router.post("/actions/{action_id}/approve")
def approve(action_id: int, body: ApproveIn, s: DB, user: User = Depends(require("approver"))) -> dict[str, object]:
    try:
        actions.approve(s, action_id, body.payload_hash, user.email)
    except Conflict as exc:
        raise _conflict(exc) from exc
    s.commit()
    return {"id": action_id, "status": "approved"}


@router.post("/actions/{action_id}/reject")
def reject(action_id: int, s: DB, user: User = Depends(require("approver"))) -> dict[str, object]:
    try:
        actions.reject(s, action_id, user.email)
    except Conflict as exc:
        raise _conflict(exc) from exc
    s.commit()
    return {"id": action_id, "status": "rejected"}


@router.post("/actions/{action_id}/mark-verified")
def mark_verified(
    action_id: int, body: VerifiedIn, s: DB, user: User = Depends(require("approver"))
) -> dict[str, object]:
    """A human looked for the `ref: A-<id>` marker after an unknown-outcome write. Found -> executed. Not found -> the
    action returns to awaiting_approval and needs a fresh approval before anything is written again."""
    new = "executed" if body.outcome == "executed" else "awaiting_approval"
    values: dict[str, object] = {"status": new}
    if new == "awaiting_approval":
        values.update(approved_by=None, approved_at=None, approved_hash=None, error=None)
    res = s.execute(
        update(PendingAction)
        .where(PendingAction.id == action_id, PendingAction.status == "needs_verification")
        .values(**values)
        .returning(PendingAction.id)
    )
    if res.first() is None:
        raise HTTPException(409, "action is not awaiting verification")
    s.add(
        AuditLog(
            actor=user.email,
            entity="pending_action",
            entity_id=action_id,
            action="verified_" + body.outcome,
            from_status="needs_verification",
            to_status=new,
        )
    )
    s.commit()
    return {"id": action_id, "status": new}
