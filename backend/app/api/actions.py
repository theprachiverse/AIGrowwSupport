"""Approval-gate endpoints. Every route takes ONE action id; approving needs the hash the reviewer saw (impl 11)."""

import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, update

from app.api.deps import DB
from app.approvals import actions
from app.approvals.email_html import visible_text
from app.approvals.errors import Conflict
from app.auth import require
from app.db.models import AuditLog, PendingAction, Pulse, WeeklyRun
from app.pipelines.draft_actions import User
from app.privacy.detectors import find_pii
from app.privacy.normalize import normalize
from app.settings import settings

router = APIRouter()
MAX_WORDS = 250


class ApproveIn(BaseModel):
    payload_hash: str = Field(min_length=64, max_length=64)


class SendIn(ApproveIn):
    recipients: list[str] | None = Field(
        default=None, max_length=20
    )  # None: the default list; else exactly these (1 to 5)


class VerifiedIn(BaseModel):
    outcome: Literal["executed", "not_executed"]


def _text_of(a: PendingAction) -> str:
    p = a.payload
    return str(p.get("text") or p.get("body") or "") if isinstance(p, dict) else ""


def _validators(a: PendingAction, pulse_words: int | None = None) -> list[dict[str, object]]:
    text = _text_of(a)
    out: list[dict[str, object]] = [
        {
            "name": "payload_hash_matches",
            "passed": a.payload_hash == actions.action_hash(a.type, a.target, a.payload, a.recipients),
            "detail": "",
        }
    ]
    html = a.payload.get("html") if isinstance(a.payload, dict) else None
    if html:
        out += [
            {"name": "html_inert", "passed": not re.search(r"<(script|iframe|object|embed|form)|(?<![\w-])on[a-z]+\s*=|javascript:", html, re.I), "detail": "no script, form, frame or event handler"},
            {"name": "html_ref_marker", "passed": f"ref: A-{a.id}" in html, "detail": f"ref: A-{a.id}"},
            {"name": "html_no_pii", "passed": not find_pii(normalize(visible_text(html))), "detail": ""},
        ]  # fmt: skip
    if text:
        n = len(text.split())
        out += [
            {"name": "no_pii", "passed": not find_pii(normalize(text)), "detail": ""},
            {"name": "ref_marker", "passed": f"ref: A-{a.id}" in text, "detail": f"ref: A-{a.id}"},
        ]
        if a.type in _EMAIL_TYPES and pulse_words is not None:
            # the 250-word cap is the PULSE's; the email also carries the explainer, which has its own 6-bullet cap
            out.append(
                {
                    "name": f"pulse_max_words({MAX_WORDS})",
                    "passed": pulse_words <= MAX_WORDS,
                    "detail": f"pulse {pulse_words} words (explainer and ref are sent alongside)",
                }
            )
        elif a.type == "GDOC_APPEND_PULSE":
            out.append(
                {
                    "name": f"max_words({MAX_WORDS})",
                    "passed": n <= MAX_WORDS + 40,
                    "detail": f"{n} words incl. ref",
                }
            )
    return out


_EMAIL_TYPES = ("GMAIL_DRAFT_PULSE", "GMAIL_SEND_PULSE")
_LIVE_SEND = ("approved", "executing", "executed", "needs_verification")


def _recipients(a: PendingAction) -> list[str] | None:
    if a.type not in _EMAIL_TYPES:
        return None
    if a.recipients:
        return list(a.recipients)
    to = a.target.get("to")
    return list(settings.gmail_pulse_to) if to == actions.GMAIL_TO_REF else list(to or [])


def _send_info(s: DB, a: PendingAction) -> dict[str, object] | None:
    """For an executed draft: whether the approver may send it, or what already happened to the send."""
    if a.type != "GMAIL_DRAFT_PULSE" or a.status != "executed":
        return None
    sent = s.scalars(
        select(PendingAction)
        .where(
            PendingAction.type == "GMAIL_SEND_PULSE",
            PendingAction.weekly_run_id == a.weekly_run_id,
            PendingAction.subject_id == a.subject_id,
        )
        .order_by(PendingAction.id.desc())
    ).all()
    live = next((x for x in sent if x.status in _LIVE_SEND), None)
    return {
        "enabled": settings.gmail_send_enabled,
        "can_send": settings.gmail_send_enabled and live is None,
        "action_id": live.id if live else None,
        "status": live.status if live else None,
        "url": live.external_url if live else None,
    }


def _pulse_words(s: DB, a: PendingAction) -> int | None:
    pulse = s.get(Pulse, a.subject_id) if a.type in _EMAIL_TYPES and a.subject_id else None
    return pulse.word_count if pulse else None


def _view(s: DB, a: PendingAction) -> dict[str, object]:
    run = s.get(WeeklyRun, a.weekly_run_id) if a.weekly_run_id else None
    kind = {
        "GDOC_APPEND_PULSE": "google_doc",
        "GDOC_APPEND_EXPLAINER": "google_doc",
        "GMAIL_DRAFT_PULSE": "gmail_draft",
        "GMAIL_SEND_PULSE": "gmail_send",
    }.get(a.type, "internal")
    return {
        "id": a.id, "type": a.type, "status": a.status, "error": a.error, "external_ref": a.external_ref,
        "weekly_run": {"iso_year": run.iso_year, "iso_week": run.iso_week} if run else None,
        "external_url": a.external_url, "send": _send_info(s, a),
        "destination": {
            "kind": kind, "heading": a.target.get("heading") or a.target.get("subject") or a.target.get("ref"),
            "to": _recipients(a), "subject": a.target.get("subject"),
            "doc_url": a.external_url if kind == "google_doc" else None,
            "new_doc": a.target.get("doc_id") in ("", actions.DOC_AUTO_REF) if kind == "google_doc" else None,
        },
        "payload_preview": _text_of(a) or str(a.payload), "payload_hash": a.payload_hash,
        "payload_html": a.payload.get("html") if isinstance(a.payload, dict) else None, "validators": _validators(a, _pulse_words(s, a)),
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


@router.post("/actions/{action_id}/send")
def send(action_id: int, body: SendIn, s: DB, user: User = Depends(require("approver"))) -> dict[str, object]:
    """Send a reviewed Gmail draft. The caller names the draft, the hash of the content they reviewed and, if they changed it,
    the exact recipient list (1 to 5 addresses). Without `recipients` the default list from the setting is used."""
    try:
        send_id = actions.send_reviewed_draft(s, action_id, body.payload_hash, user.email, body.recipients)
    except actions.InvalidRecipients as exc:
        raise HTTPException(422, str(exc)) from exc
    except Conflict as exc:
        raise _conflict(exc) from exc
    s.commit()
    return {"id": send_id, "status": "approved", "draft_id": action_id}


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
