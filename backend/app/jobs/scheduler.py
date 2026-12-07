"""APScheduler cron jobs with advisory-lock leadership (impl 6).

Only one worker process holds the PostgreSQL advisory lock and schedules; the others just run jobs.
On a non-PostgreSQL engine (tests, local SQLite) the process is always the leader.
"""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import Connection, Engine, text

from app.db.base import make_session_factory
from app.jobs.queue import enqueue
from app.settings import settings

LOCK_KEY = 718_001  # arbitrary constant shared by all workers


def previous_iso_week(today: date) -> tuple[int, int]:
    """The ISO (year, week) that ended before `today`'s week (the week the weekly loop reports on)."""
    year, week, _ = (today - timedelta(days=7)).isocalendar()
    return year, week


def today_in_tz(tz_name: str | None = None, now: datetime | None = None) -> date:
    tz = ZoneInfo(tz_name or settings.tz_name)
    return (now.astimezone(tz) if now else datetime.now(tz)).date()


def acquire_leadership(engine: Engine) -> Connection | None:
    """Return the connection that holds the lock (keep it open for the process lifetime), or None if not leader."""
    conn = engine.connect()
    if engine.dialect.name != "postgresql":
        return conn
    if conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK_KEY}).scalar():
        return conn
    conn.close()
    return None


def _enqueue(engine: Engine, kind: str, payload: dict[str, int | str] | None = None) -> None:
    factory = make_session_factory(engine)
    with factory() as s, s.begin():
        enqueue(s, kind, payload or {})


def enqueue_weekly_for_previous_week(engine: Engine) -> None:
    year, week = previous_iso_week(today_in_tz())
    _enqueue(engine, "weekly_loop", {"iso_year": year, "iso_week": week})


def build_scheduler(engine: Engine) -> BackgroundScheduler:
    tz = settings.tz_name
    sch = BackgroundScheduler(timezone=tz)
    sch.add_job(
        enqueue_weekly_for_previous_week,
        CronTrigger.from_crontab(settings.weekly_cron, timezone=tz),
        args=[engine],
        id="weekly_loop",
    )
    sch.add_job(
        _enqueue,
        CronTrigger(hour=2, minute=0, timezone=tz),
        args=[engine, "corpus_refresh"],
        id="corpus_refresh",
    )
    sch.add_job(
        _enqueue,
        CronTrigger(hour=3, minute=0, timezone=tz),
        args=[engine, "expire_actions"],
        id="expire_actions",
    )
    sch.add_job(
        _enqueue, "interval", minutes=10, args=[engine, "recover_stale"], id="recover_stale"
    )
    return sch


def start_scheduler(engine: Engine) -> tuple[BackgroundScheduler, Connection] | None:
    conn = acquire_leadership(engine)
    if conn is None:
        return None  # another worker is the leader
    sch = build_scheduler(engine)
    sch.start()
    return sch, conn
