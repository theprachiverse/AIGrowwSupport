"""Approval gate (impl 11): one human decision approves exactly one action, bound to its payload hash.

There is no function here that takes more than one action id, and `approve()` touches no other action.
The conditional UPDATE is the whole guard: it only matches an `awaiting_approval` row whose hash is the one the
reviewer saw, so a stale page, a double click or a payload edited after display can never be approved.
"""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.approvals.errors import Conflict
from app.approvals.hashing import payload_hash
from app.db.models import AuditLog, Explainer, PendingAction, Pulse, WeeklyRun
from app.jobs.queue import enqueue
from app.settings import settings

EXPIRY_DAYS = 7
DOC_AUTO_REF = "auto:new-doc"  # no document configured: one is created on first approval and reused afterwards
GMAIL_TO_REF = "env:GMAIL_PULSE_TO"  # recipients resolve from worker config at execution; no addresses in the database


def action_hash(type_: str, target: dict[str, Any], payload: dict[str, Any]) -> str:
    return payload_hash({"type": type_, "target": target, "payload": payload})


def _audit(
    s: Session,
    actor: str,
    action_id: int,
    action: str,
    frm: str | None,
    to: str | None,
    meta: dict[str, Any] | None = None,
) -> None:
    s.add(
        AuditLog(
            actor=actor,
            entity="pending_action",
            entity_id=action_id,
            action=action,
            from_status=frm,
            to_status=to,
            meta=meta,
        )
    )


def render_explainer(ex: Explainer) -> str:
    lines = [str(ex.title), ""] + [f"• {b['text']}" for b in ex.bullets] + ["", "Sources: " + " · ".join(ex.links)]
    return "\n".join(lines)


def create_actions_for_run(s: Session, run: WeeklyRun, pulse: Pulse, ex: Explainer) -> list[PendingAction]:
    """The four actions of a weekly run. The visible `ref: A-<id>` marker (R11) lets a human find an external write
    in the doc/inbox and match it to its action, so an unknown-outcome write can be verified rather than retried."""
    heading = f"Weekly Pulse {run.iso_year}-W{run.iso_week:02d}"
    doc = {"doc_id": settings.gdoc_pulse_doc_id or DOC_AUTO_REF}
    specs: list[tuple[str, int, dict[str, Any], Any]] = [
        ("GDOC_APPEND_PULSE", pulse.id, {**doc, "heading": heading}, lambda r: {"text": f"{pulse.body}\n\n{r}"}),
        ("GDOC_APPEND_EXPLAINER", ex.id, {**doc, "heading": f"Explainer {ex.code}"}, lambda r: {"text": f"{render_explainer(ex)}\n\n{r}"}),
        ("GMAIL_DRAFT_PULSE", pulse.id, {"to": GMAIL_TO_REF, "subject": heading}, lambda r: {"body": f"{pulse.body}\n\n{render_explainer(ex)}\n\n{r}"}),
        ("PUBLISH_CANONICAL_EXPLAINER", ex.id, {"store": "canonical_explainers", "ref": ex.code}, lambda _r: {"title": ex.title, "bullets": ex.bullets, "links": ex.links}),
    ]  # fmt: skip
    out = []
    for type_, subject_id, target, make in specs:
        a = PendingAction(
            weekly_run_id=run.id,
            type=type_,
            subject_id=subject_id,
            target=target,
            payload={},
            payload_hash="",
            status="awaiting_approval",
        )
        s.add(a)
        s.flush()  # the id feeds the visible marker
        a.payload = make(f"ref: A-{a.id}")
        a.payload_hash = action_hash(type_, target, a.payload)
        _audit(s, "system", a.id, "created", None, "awaiting_approval")
        out.append(a)
    return out


def approve(s: Session, action_id: int, seen_hash: str, user_email: str) -> None:
    now = datetime.now(UTC)
    row = s.execute(
        update(PendingAction)
        .where(
            PendingAction.id == action_id,
            PendingAction.status == "awaiting_approval",
            PendingAction.payload_hash == seen_hash,
        )
        .values(status="approved", approved_by=user_email, approved_at=now, approved_hash=seen_hash)
        .returning(PendingAction.id)
    ).first()
    if row is None:
        raise Conflict("action changed, already decided, or expired; reload and review again")
    _audit(s, user_email, action_id, "approved", "awaiting_approval", "approved")
    enqueue(s, "execute_action", {"action_id": action_id})  # same transaction: approved <=> exactly one job


def send_reviewed_draft(s: Session, draft_id: int, seen_hash: str, user_email: str) -> int:
    """The approver reviewed an executed Gmail draft and clicked Send. That click is the one human decision for the send:
    it creates ONE new GMAIL_SEND_PULSE action, already approved and bound to the exact content of the draft they saw
    (seen_hash must still be the draft's hash), and queues it. Returns the new action id."""
    if not settings.gmail_send_enabled:
        raise Conflict("sending is switched off; set GMAIL_SEND_ENABLED=true to allow it")
    draft = s.get(PendingAction, draft_id)
    if draft is None or draft.type != "GMAIL_DRAFT_PULSE" or draft.status != "executed":
        raise Conflict("only an executed Gmail draft can be sent")
    if draft.payload_hash != seen_hash:
        raise Conflict("the draft changed since you reviewed it; reload and review again")
    live = ("approved", "executing", "executed", "needs_verification")
    if s.scalar(
        select(PendingAction.id)
        .where(
            PendingAction.type == "GMAIL_SEND_PULSE",
            PendingAction.weekly_run_id == draft.weekly_run_id,
            PendingAction.subject_id == draft.subject_id,
            PendingAction.status.in_(live),
        )
        .limit(1)
    ):
        raise Conflict("this pulse email was already sent or is being sent")
    send = PendingAction(
        weekly_run_id=draft.weekly_run_id,
        type="GMAIL_SEND_PULSE",
        subject_id=draft.subject_id,
        target=draft.target,
        payload={},
        payload_hash="",
        status="approved",
    )
    s.add(send)
    s.flush()  # the id feeds the visible marker
    send.payload = {"body": str(draft.payload["body"]).replace(f"ref: A-{draft.id}", f"ref: A-{send.id}")}
    h = action_hash(send.type, send.target, send.payload)
    send.payload_hash, send.approved_hash = h, h
    send.approved_by, send.approved_at = user_email, datetime.now(UTC)
    _audit(s, "system", send.id, "created", None, "approved", {"from_draft": draft.id})
    _audit(s, user_email, send.id, "approved", None, "approved", {"reviewed_draft": draft.id, "send": True})
    enqueue(s, "execute_action", {"action_id": send.id})
    return send.id


def reject(s: Session, action_id: int, user_email: str) -> None:
    row = s.execute(
        update(PendingAction)
        .where(PendingAction.id == action_id, PendingAction.status == "awaiting_approval")
        .values(status="rejected")
        .returning(PendingAction.id)
    ).first()
    if row is None:
        raise Conflict("action already decided or expired")
    _audit(s, user_email, action_id, "rejected", "awaiting_approval", "rejected")


def expire_stale(s: Session, *, now: datetime | None = None, days: int = EXPIRY_DAYS) -> int:
    """Approvals nobody acted on for `days` days expire; they must be regenerated, never approved from a stale page."""
    cutoff = (now or datetime.now(UTC)) - timedelta(days=days)
    ids = [
        i
        for (i,) in s.execute(
            select(PendingAction.id).where(
                PendingAction.status == "awaiting_approval", PendingAction.created_at < cutoff
            )
        )
    ]
    for i in ids:
        s.execute(
            update(PendingAction)
            .where(PendingAction.id == i, PendingAction.status == "awaiting_approval")
            .values(status="expired")
        )
        _audit(s, "system", i, "expired", "awaiting_approval", "expired")
    return len(ids)
