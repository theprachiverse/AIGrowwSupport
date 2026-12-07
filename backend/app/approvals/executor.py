"""Executes ONE approved action (impl 11). Claim -> re-verify the hash -> external write -> record the outcome.

Safety properties:
 - the claim is a conditional UPDATE (approved -> executing), so two workers can never both run an action;
 - the payload is re-hashed and must equal the hash the human approved, otherwise nothing is sent;
 - an external write whose outcome is unknown (timeout, crash while executing) is NEVER retried automatically: it goes
   to `needs_verification` so a human can look for the `ref: A-<id>` marker first (R11).
"""

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import update
from sqlalchemy.orm import Session, sessionmaker

from app.approvals.actions import action_hash
from app.db.base import make_session_factory
from app.db.models import AuditLog, CanonicalChunk, Explainer, PendingAction
from app.jobs.handlers import register
from app.mcp_clients import gmail, google_docs
from app.mcp_clients.base import MCPUnknownOutcome
from app.retrieval import embed
from app.settings import settings

log = logging.getLogger("executor")
STALE_MINUTES = 10


def publish_explainer(s: Session, explainer_id: int) -> str:
    """Internal write, no MCP: the explainer becomes searchable by the response loop (weekly -> response connection)."""
    ex = s.get(Explainer, explainer_id)
    if ex is None:
        raise ValueError("explainer not found")
    if ex.status != "pending_approval":  # retired or already published: never resurrect or duplicate it
        raise ValueError(f"explainer is {ex.status}, not pending approval")
    texts = [b["text"] for b in ex.bullets]
    for i, (b, vec) in enumerate(zip(ex.bullets, embed.embed_passages(texts), strict=True)):
        s.add(
            CanonicalChunk(
                explainer_id=ex.id,
                bullet_idx=i,
                text=b["text"],
                source_id=b["source_id"],
                chunk_id=b.get("chunk_id"),
                embedding=vec,
            )
        )
    ex.status, ex.published_at = "published", datetime.now(UTC)
    return f"explainer-{ex.code}"


def _finish(
    factory: sessionmaker[Session], action_id: int, status: str, *, ref: str | None = None, error: str | None = None
) -> None:
    values: dict[str, object] = {"status": status, "external_ref": ref, "error": error}
    if status == "executed":
        values["executed_at"] = datetime.now(UTC)
    if status == "awaiting_approval":  # payload changed after approval: the approval is void
        values.update(approved_by=None, approved_at=None, approved_hash=None)
    with factory() as s, s.begin():
        s.execute(update(PendingAction).where(PendingAction.id == action_id).values(**values))
        s.add(
            AuditLog(
                actor="worker",
                entity="pending_action",
                entity_id=action_id,
                action=status,
                from_status="executing",
                to_status=status,
                meta=None,
            )
        )


def execute(action_id: int, factory: sessionmaker[Session] | None = None) -> str:
    factory = factory or make_session_factory()
    with factory() as s, s.begin():
        claimed = s.execute(
            update(PendingAction)
            .where(PendingAction.id == action_id, PendingAction.status == "approved")
            .values(status="executing", claimed_at=datetime.now(UTC))
            .returning(PendingAction.id)
        ).first()
        a = s.get(PendingAction, action_id) if claimed else None
        snap = (a.type, a.target, a.payload, a.approved_hash, a.subject_id) if a else None
    if snap is None:
        return "skipped"  # already executed, rejected or never approved
    type_, target, payload, approved_hash, subject_id = snap
    if action_hash(type_, target, payload) != approved_hash:
        _finish(factory, action_id, "awaiting_approval", error="payload changed after approval")
        return "hash_mismatch"
    try:
        if type_ in ("GDOC_APPEND_PULSE", "GDOC_APPEND_EXPLAINER"):
            ref = google_docs.append_text(target["doc_id"], payload["text"], action_id=action_id, factory=factory)
        elif type_ == "GMAIL_DRAFT_PULSE":
            to = settings.gmail_pulse_to if target["to"] == "env:GMAIL_PULSE_TO" else list(target["to"])
            if not to:
                raise ValueError("no recipients configured")
            ref = gmail.create_draft(to, target["subject"], payload["body"], action_id=action_id, factory=factory)
        elif type_ == "PUBLISH_CANONICAL_EXPLAINER":
            with factory() as s, s.begin():
                ref = publish_explainer(s, int(subject_id or 0))
        else:
            raise ValueError("unknown action type")
    except MCPUnknownOutcome as exc:
        _finish(factory, action_id, "needs_verification", error=type(exc).__name__)
        return "needs_verification"
    except Exception as exc:  # noqa: BLE001 - recorded on the action, shown to the approver
        _finish(factory, action_id, "failed", error=type(exc).__name__)
        return "failed"
    _finish(factory, action_id, "executed", ref=ref)
    return "executed"


def recover_stale(factory: sessionmaker[Session] | None = None, *, now: datetime | None = None) -> int:
    """A worker died mid-write. Do not retry: the write may have landed. Mark it for a human to verify."""
    factory = factory or make_session_factory()
    cutoff = (now or datetime.now(UTC)) - timedelta(minutes=STALE_MINUTES)
    with factory() as s, s.begin():
        res = s.execute(
            update(PendingAction)
            .where(PendingAction.status == "executing", PendingAction.claimed_at < cutoff)
            .values(status="needs_verification")
            .returning(PendingAction.id)
        )
        ids = [i for (i,) in res]
        for i in ids:
            s.add(
                AuditLog(
                    actor="system",
                    entity="pending_action",
                    entity_id=i,
                    action="needs_verification",
                    from_status="executing",
                    to_status="needs_verification",
                    meta=None,
                )
            )
    return len(ids)


register("execute_action")(lambda action_id: execute(int(action_id)))
