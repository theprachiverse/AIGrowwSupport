"""Run the weekly loop once from the command line: the entry point of the scheduled GitHub Actions job.

    cd backend && uv run python -m app.scripts.run_weekly                  # the week that just ended
    cd backend && uv run python -m app.scripts.run_weekly --year 2026 --week 51

Why this exists: the free Streamlit host sleeps, so the in-app scheduler never fires there. A scheduled job that runs
outside the app does the same work against the same database (Neon), and the result appears on the Weekly Pulse page.

Safe to run again and again: a week that is already `awaiting_approval` or `completed` is left alone, a `needs_attention`
week (for example every free model was rate limited) resumes at its last finished step, and on PostgreSQL a per-week
advisory lock stops this job and a click in the app from running the same week at once. Nothing is written to Google or
sent by email here: the loop only creates pending actions that an approver must approve.

Exit codes: 0 finished (or already running elsewhere), 2 needs attention (run it again later), 1 failed.
"""

import argparse
import logging
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

BACKEND = Path(__file__).resolve().parents[2]
log = logging.getLogger("run_weekly")

EXIT_DONE, EXIT_FAILED, EXIT_ATTENTION = 0, 1, 2
DONE_STATUSES = ("awaiting_approval", "completed")


def _migrate() -> None:
    """Bring the database up to date, as the app does when it starts (a new migration may not have reached it yet)."""
    from app.db.base import Base, get_engine
    from app.settings import settings

    if settings.database_url.startswith("sqlite"):
        import app.db.models  # noqa: F401  (registers every table)

        Base.metadata.create_all(get_engine())
        return
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "app" / "db" / "migrations"))
    command.upgrade(cfg, "head")


def _week(year: int | None, week: int | None) -> tuple[int, int]:
    if (year is None) != (week is None):
        raise SystemExit("give both --year and --week, or neither")
    if year is not None and week is not None:
        date.fromisocalendar(year, week, 1)  # ValueError for a week that does not exist
        return year, week
    from app.jobs.scheduler import previous_iso_week, today_in_tz

    return previous_iso_week(today_in_tz())


def main(
    argv: Sequence[str] | None = None,
    *,
    factory: sessionmaker[Session] | None = None,
    store: Any = None,
    allowlist: Any = None,
) -> int:
    ap = argparse.ArgumentParser(description="Run (or resume) the weekly loop for one ISO week.")
    ap.add_argument("--year", type=int, help="ISO year; default: the week that just ended")
    ap.add_argument("--week", type=int, help="ISO week number; default: the week that just ended")
    ap.add_argument("--no-migrate", action="store_true", help="do not upgrade the database schema first")
    args = ap.parse_args(argv)

    from app.db.models import WeeklyRun
    from app.pipelines.weekly_loop import run_weekly

    try:
        year, week = _week(args.year, args.week)
    except ValueError:
        print("not a valid ISO week", file=sys.stderr)
        return EXIT_FAILED
    label = f"{year}-W{week:02d}"

    if factory is None:
        from app.db.base import make_session_factory

        if not args.no_migrate:
            _migrate()
        factory = make_session_factory()

    try:
        run_id = run_weekly(year, week, factory=factory, store=store, allowlist=allowlist)
    except Exception as exc:  # noqa: BLE001 - report the failure with a code, never a traceback holding review text
        print(f"weekly run {label} failed: {type(exc).__name__}", file=sys.stderr)
        log.exception("weekly run %s failed", label)
        return EXIT_FAILED

    if run_id == -1:
        print(f"weekly run {label} is already running elsewhere; nothing to do")
        return EXIT_DONE
    with factory() as s:
        run = s.get(WeeklyRun, run_id)
        status, reason, revision = (run.status, run.attention_reason, run.revision) if run else ("missing", None, 0)
    print(f"weekly run {label} (revision {revision}): {status}" + (f" - {reason}" if reason else ""))
    if status in DONE_STATUSES:
        return EXIT_DONE
    return EXIT_ATTENTION if status == "needs_attention" else EXIT_FAILED


if __name__ == "__main__":
    from app.privacy.logging import configure_logging

    configure_logging()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    raise SystemExit(main())
