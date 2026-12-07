"""Human actions on drafts (impl 9.7): edit, approve, reject. Each touches only the `drafts` row (plus versions/audit)."""

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.agents.reviewer import deterministic_flags
from app.db.models import AuditLog, Draft, DraftVersion
from app.privacy.types import assert_clean
from app.retrieval.sources import Allowlist
from app.scope.templates import RenderedDraft


class ActionError(Exception):
    pass


@dataclass(frozen=True)
class User:
    email: str
    role: str = "support"


def edit_draft(s: Session, draft_id: int, new_body: str, user: User, allowlist: Allowlist) -> tuple[Draft, list[str]]:
    d = s.get(Draft, draft_id, with_for_update=True)
    if d is None:
        raise ActionError("draft not found")
    clean = assert_clean(new_body, what="edited draft")  # PII -> PIILeakError (HTTP 422 in the API)
    warnings = [
        f.code for f in deterministic_flags(RenderedDraft(str(clean), d.citation_url, d.footer), d.route, [], allowlist)
        if f.code != "unsupported_number"
    ]  # shown, not blocking (number grounding needs the chunks)  # fmt: skip
    d.version += 1
    s.add(DraftVersion(draft_id=d.id, version=d.version, body=clean, edited_by=user.email))
    d.body = clean
    s.add(AuditLog(actor=user.email, entity="draft", entity_id=d.id, action="edited", meta={"version": d.version}))
    s.flush()
    return d, warnings


def _decide(s: Session, draft_id: int, user: User, status: str, reason: str | None = None) -> Draft:
    res = s.execute(
        update(Draft)
        .where(Draft.id == draft_id, Draft.status.in_(("ready", "flagged")))
        .values(status=status, decided_by=user.email, decided_at=datetime.now(UTC), reject_reason=reason)
    )
    if not res.rowcount:  # type: ignore[attr-defined]
        raise ActionError("draft is not awaiting a decision")
    s.add(AuditLog(actor=user.email, entity="draft", entity_id=draft_id, action=status, to_status=status))
    s.flush()
    d = s.get(Draft, draft_id)
    assert d is not None
    s.refresh(d)
    return d


def approve_draft(s: Session, draft_id: int, user: User) -> Draft:
    return _decide(s, draft_id, user, "approved")


def reject_draft(s: Session, draft_id: int, user: User, reason: str) -> Draft:
    return _decide(s, draft_id, user, "rejected", assert_clean(reason, what="reject reason")[:300])
