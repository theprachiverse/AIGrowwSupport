"""Postgres-backed job queue (impl 6). Payloads carry IDs only, never free text.

`claim()` is a single atomic UPDATE ... WHERE id = (SELECT ...) RETURNING statement, so two workers can never
claim the same row. On PostgreSQL the subselect adds FOR UPDATE SKIP LOCKED so workers do not block each other;
SQLite (used in tests) serialises writers, which gives the same guarantee.
"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from app.db.models import Job

BACKOFF_BASE_SECONDS = 30
_SCRUB = re.compile(r"[^A-Za-z0-9_ .:\-]")


@dataclass(frozen=True)
class ClaimedJob:
    id: int
    kind: str
    payload: dict[str, Any]
    attempts: int
    max_attempts: int


def utcnow() -> datetime:
    return datetime.now(UTC)


def enqueue(
    session: Session,
    kind: str,
    payload: dict[str, Any] | None = None,
    *,
    priority: int = 0,
    max_attempts: int = 3,
    run_after: datetime | None = None,
) -> int:
    payload = payload or {}
    if not all(isinstance(v, int | str) and not isinstance(v, bool) for v in payload.values()):
        raise TypeError("job payloads carry IDs only (int/str), never free text or nested data")
    if any(isinstance(v, str) and len(v) > 64 for v in payload.values()):
        raise ValueError("job payload strings must be short identifiers")
    job = Job(
        kind=kind,
        payload=payload,
        priority=priority,
        max_attempts=max_attempts,
        run_after=run_after or utcnow(),
    )
    session.add(job)
    session.flush()
    return job.id


def claim(session: Session, worker: str, *, now: datetime | None = None) -> ClaimedJob | None:
    skip = "FOR UPDATE SKIP LOCKED" if session.get_bind().dialect.name == "postgresql" else ""
    stmt = text(
        f"""
        UPDATE jobs SET status='running', locked_by=:worker, locked_at=:now, attempts=attempts+1
        WHERE id = (
          SELECT id FROM jobs
          WHERE status='queued' AND run_after <= :now
          ORDER BY priority DESC, id
          {skip}
          LIMIT 1)
        RETURNING id, kind, payload, attempts, max_attempts
        """
    )
    row = session.execute(stmt, {"worker": worker, "now": now or utcnow()}).first()
    if row is None:
        return None
    payload = row.payload
    if isinstance(payload, str):  # SQLite returns JSON as text from a raw statement
        import json

        payload = json.loads(payload)
    return ClaimedJob(row.id, row.kind, payload, row.attempts, row.max_attempts)


def complete(session: Session, job_id: int) -> None:
    session.execute(
        update(Job).where(Job.id == job_id).values(status="done", locked_by=None, last_error=None)
    )


def scrub_error(exc: BaseException) -> str:
    """Type name plus a scrubbed, truncated message. Never stores raw user text (messages may echo input)."""
    return f"{type(exc).__name__}: {_SCRUB.sub('', str(exc))[:120]}".rstrip(": ")


def fail(session: Session, job_id: int, error: str, *, now: datetime | None = None) -> str:
    """Retry with exponential backoff, or mark `dead` once max_attempts is reached. Returns the new status."""
    job = session.execute(select(Job).where(Job.id == job_id)).scalar_one()
    dead = job.attempts >= job.max_attempts
    job.status = "dead" if dead else "queued"
    job.run_after = (now or utcnow()) + timedelta(seconds=BACKOFF_BASE_SECONDS * 2**job.attempts)
    job.last_error = error[:200]
    job.locked_by = None
    return job.status


def requeue_stale(
    session: Session, *, older_than: timedelta = timedelta(minutes=15), now: datetime | None = None
) -> int:
    """Jobs left `running` by a crashed worker go back to the queue."""
    cutoff = (now or utcnow()) - older_than
    res = session.execute(
        update(Job)
        .where(Job.status == "running", Job.locked_at < cutoff)
        .values(status="queued", locked_by=None)
    )
    return int(res.rowcount or 0)  # type: ignore[attr-defined]
