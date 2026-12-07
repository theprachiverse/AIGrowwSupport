"""Question intake: redact first, store only redacted text, enqueue the respond job (arch 5, impl 9)."""

from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.db.models import Question
from app.jobs.queue import enqueue
from app.privacy import redact
from app.settings import settings


def iso_week_ist(now: datetime | None = None) -> tuple[int, int]:
    tz = ZoneInfo(settings.tz_name)
    d = (now.astimezone(tz) if now else datetime.now(tz)).isocalendar()
    return d.year, d.week


def create_question(session: Session, raw_text: str, *, now: datetime | None = None) -> Question:
    """The raw text never reaches the database, a job payload or a log: only the redacted copy does."""
    r = redact(raw_text)
    year, week = iso_week_ist(now)
    q = Question(text=r.text, pii_redacted=r.had_pii, pii_types=sorted(r.counts), iso_year=year, iso_week=week)
    session.add(q)
    session.flush()
    enqueue(session, "respond", {"question_id": q.id})
    return q
