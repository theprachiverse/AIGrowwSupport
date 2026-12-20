"""Approval gate (impl 11): one human decision approves exactly one action, bound to its payload hash.

There is no function here that takes more than one action id, and `approve()` touches no other action.
The conditional UPDATE is the whole guard: it only matches an `awaiting_approval` row whose hash is the one the
reviewer saw, so a stale page, a double click or a payload edited after display can never be approved.
"""

import re
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.approvals.email_html import PulseEmail, ThemeRow, render_pulse_email
from app.approvals.errors import Conflict
from app.approvals.hashing import payload_hash
from app.db.models import (
    AuditLog,
    Confusion,
    Explainer,
    PendingAction,
    Pulse,
    PulseQuote,
    PulseRepeatedQuestion,
    QuestionCluster,
    Review,
    Theme,
    WeeklyRun,
)
from app.jobs.queue import enqueue
from app.settings import settings

EXPIRY_DAYS = 7
DOC_AUTO_REF = "auto:new-doc"  # no document configured: one is created on first approval and reused afterwards
GMAIL_TO_REF = "env:GMAIL_PULSE_TO"  # recipients resolve from worker config at execution; no addresses in the database


def action_hash(
    type_: str, target: dict[str, Any], payload: dict[str, Any], recipients: list[str] | None = None
) -> str:
    body: dict[str, Any] = {"type": type_, "target": target, "payload": payload}
    if recipients:  # only when set, so every existing action keeps the hash it was approved with
        body["recipients"] = recipients
    return payload_hash(body)


MAX_RECIPIENTS = 5
_EMAIL = re.compile(r"^[a-z0-9._%+\-]{1,64}@[a-z0-9\-]+(\.[a-z0-9\-]+)+$")


class InvalidRecipients(ValueError):
    """A typed recipient list that cannot be used. Maps to HTTP 422."""


def clean_recipients(raw: list[str]) -> list[str]:
    """The only way an address typed by a person reaches the database: trimmed, lower-cased, de-duplicated, strictly shaped,
    at most MAX_RECIPIENTS, and on an allowed domain if GMAIL_ALLOWED_DOMAINS is set. At least one is required."""
    out: list[str] = []
    for r in raw:
        a = str(r).strip().lower()
        if a in out:
            continue
        if len(a) > 254 or not _EMAIL.match(a):
            raise InvalidRecipients("one of the recipients is not a valid email address")
        allowed = [d.lower().lstrip("@") for d in settings.gmail_allowed_domains]
        if allowed and a.rsplit("@", 1)[1] not in allowed:
            raise InvalidRecipients("a recipient is outside the allowed email domains")
        out.append(a)
    if not out:
        raise InvalidRecipients("add at least one recipient")
    if len(out) > MAX_RECIPIENTS:
        raise InvalidRecipients(f"at most {MAX_RECIPIENTS} recipients")
    return out


def mask_address(a: str) -> str:
    """j***@domain: what the audit log keeps of an address."""
    name, _, domain = a.partition("@")
    return f"{name[:1]}***@{domain}"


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


def email_context(s: Session, run: WeeklyRun, pulse: Pulse, ex: Explainer) -> PulseEmail:
    """The facts of the weekly pulse email, read from the same records the plain-text pulse was written from."""
    from app.pipelines.weekly.ingest import week_bounds

    themes = list(s.scalars(select(Theme).where(Theme.weekly_run_id == run.id).order_by(Theme.rank)))
    top = [t for t in themes if t.is_top3] or themes[:3]
    quotes = [
        text
        for (text,) in s.execute(
            select(Review.text)
            .join(PulseQuote, PulseQuote.review_id == Review.id)
            .where(PulseQuote.pulse_id == pulse.id)
            .order_by(PulseQuote.position)
        )
    ]
    confusion = s.scalars(select(Confusion).where(Confusion.weekly_run_id == run.id)).first()
    repeated = [
        (text, n)
        for text, n in s.execute(
            select(QuestionCluster.canonical_text, PulseRepeatedQuestion.count)
            .join(PulseRepeatedQuestion, PulseRepeatedQuestion.cluster_id == QuestionCluster.id)
            .where(PulseRepeatedQuestion.pulse_id == pulse.id)
            .order_by(PulseRepeatedQuestion.count.desc())
        )
    ]
    a, b = week_bounds(run.iso_year, run.iso_week)
    st = run.stats or {}
    return PulseEmail(
        week_label=f"Week {run.iso_week}",
        period=f"{a:%d %b} – {b:%d %b %Y}",
        reviews=int(st.get("reviews", 0)),
        themes_total=int(st.get("themes", len(themes))),
        short_excluded=int(st.get("short_excluded", 0)),
        top=[ThemeRow(t.label, t.review_count, t.description) for t in top],
        all_theme_reviews=sum(t.review_count for t in themes),
        confusion=confusion.statement if confusion else "",
        quotes=quotes,
        actions=[str(x) for x in (pulse.actions or [])],
        repeated=repeated,
        explainer_title=str(ex.title),
        explainer_bullets=[str(x["text"]) for x in ex.bullets],
        explainer_links=list(ex.links),
    )


def create_actions_for_run(s: Session, run: WeeklyRun, pulse: Pulse, ex: Explainer) -> list[PendingAction]:
    """The four actions of a weekly run. The visible `ref: A-<id>` marker (R11) lets a human find an external write
    in the doc/inbox and match it to its action, so an unknown-outcome write can be verified rather than retried."""
    heading = f"Weekly Pulse {run.iso_year}-W{run.iso_week:02d}"
    doc = {"doc_id": settings.gdoc_pulse_doc_id or DOC_AUTO_REF}
    email = email_context(s, run, pulse, ex)
    specs: list[tuple[str, int, dict[str, Any], Any]] = [
        ("GDOC_APPEND_PULSE", pulse.id, {**doc, "heading": heading}, lambda r: {"text": f"{pulse.body}\n\n{r}"}),
        ("GDOC_APPEND_EXPLAINER", ex.id, {**doc, "heading": f"Explainer {ex.code}"}, lambda r: {"text": f"{render_explainer(ex)}\n\n{r}"}),
        ("GMAIL_DRAFT_PULSE", pulse.id, {"to": GMAIL_TO_REF, "subject": heading}, lambda r: {"body": f"{pulse.body}\n\n{render_explainer(ex)}\n\n{r}", "html": render_pulse_email(email, r)}),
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


def send_reviewed_draft(
    s: Session, draft_id: int, seen_hash: str, user_email: str, recipients: list[str] | None = None
) -> int:
    """The approver reviewed an executed Gmail draft and clicked Send. That click is the one human decision for the send:
    it creates ONE new GMAIL_SEND_PULSE action, already approved and bound to the exact content of the draft they saw
    (seen_hash must still be the draft's hash), and queues it. Returns the new action id."""
    if not settings.gmail_send_enabled:
        raise Conflict("sending is switched off; set GMAIL_SEND_ENABLED=true to allow it")
    to = clean_recipients(recipients) if recipients is not None else None  # None: the default list from the setting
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
        recipients=to,
    )
    s.add(send)
    s.flush()  # the id feeds the visible marker
    old, new = f"ref: A-{draft.id}", f"ref: A-{send.id}"
    send.payload = {k: str(v).replace(old, new) for k, v in draft.payload.items()}  # body and, if present, html
    h = action_hash(send.type, send.target, send.payload, send.recipients)
    send.payload_hash, send.approved_hash = h, h
    send.approved_by, send.approved_at = user_email, datetime.now(UTC)
    _audit(s, "system", send.id, "created", None, "approved", {"from_draft": draft.id})
    _audit(
        s, user_email, send.id, "approved", None, "approved",
        {"reviewed_draft": draft.id, "send": True, **({"to": [mask_address(a) for a in to]} if to else {})},
    )  # fmt: skip
    enqueue(s, "execute_action", {"action_id": send.id})
    return send.id


def refresh_draft_email(s: Session, action_id: int) -> str:
    """Rebuild a still-undecided Gmail draft action from the run's data (e.g. to give an older draft the HTML layout).
    Only an action nobody has approved can change; the new hash is what the approver will then see and approve."""
    a = s.get(PendingAction, action_id)
    if a is None or a.type != "GMAIL_DRAFT_PULSE" or a.status != "awaiting_approval":
        raise Conflict("only an undecided Gmail draft action can be rebuilt")
    run = s.get(WeeklyRun, a.weekly_run_id)
    pulse = s.get(Pulse, a.subject_id)
    ex = s.scalars(select(Explainer).where(Explainer.weekly_run_id == a.weekly_run_id)).one()
    if run is None or pulse is None:
        raise Conflict("the run or pulse behind this action no longer exists")
    ref = f"ref: A-{a.id}"
    a.payload = {
        "body": f"{pulse.body}\n\n{render_explainer(ex)}\n\n{ref}",
        "html": render_pulse_email(email_context(s, run, pulse, ex), ref),
    }
    a.payload_hash = action_hash(a.type, a.target, a.payload)
    _audit(s, "system", a.id, "payload_rebuilt", "awaiting_approval", "awaiting_approval")
    return a.payload_hash


def reissue_draft_email(s: Session, old_id: int) -> int:
    """A Gmail draft that was already created (e.g. before the HTML layout existed) cannot change, and must not be edited
    in place. This adds a NEW draft action for the same pulse, built the way a fresh run builds it, awaiting its own
    approval; the old draft stays in Gmail for a person to delete. Returns the new action id."""
    old = s.get(PendingAction, old_id)
    if old is None or old.type != "GMAIL_DRAFT_PULSE" or old.status == "awaiting_approval":
        raise Conflict("only a decided Gmail draft action can be reissued (an undecided one can be rebuilt instead)")
    if s.scalar(
        select(PendingAction.id)
        .where(
            PendingAction.type == "GMAIL_DRAFT_PULSE",
            PendingAction.weekly_run_id == old.weekly_run_id,
            PendingAction.status == "awaiting_approval",
        )
        .limit(1)
    ):
        raise Conflict("a new draft for this pulse is already waiting for approval")
    run, pulse = s.get(WeeklyRun, old.weekly_run_id), s.get(Pulse, old.subject_id)
    ex = s.scalars(select(Explainer).where(Explainer.weekly_run_id == old.weekly_run_id)).one()
    if run is None or pulse is None:
        raise Conflict("the run or pulse behind this action no longer exists")
    new = PendingAction(
        weekly_run_id=old.weekly_run_id,
        type="GMAIL_DRAFT_PULSE",
        subject_id=old.subject_id,
        target=old.target,
        payload={},
        payload_hash="",
        status="awaiting_approval",
    )
    s.add(new)
    s.flush()  # the id feeds the visible marker
    ref = f"ref: A-{new.id}"
    new.payload = {
        "body": f"{pulse.body}\n\n{render_explainer(ex)}\n\n{ref}",
        "html": render_pulse_email(email_context(s, run, pulse, ex), ref),
    }
    new.payload_hash = action_hash(new.type, new.target, new.payload)
    _audit(s, "system", new.id, "created", None, "awaiting_approval", {"reissued_from": old.id})
    return new.id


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
