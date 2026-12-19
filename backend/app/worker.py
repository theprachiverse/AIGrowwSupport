"""Worker entrypoint: `python -m app.worker`.

Loop: claim one job -> dispatch by `kind` -> complete or fail (retry with backoff, then `dead`).
The scheduler (weekly loop, corpus refresh, expiry, stale recovery) runs only in the process that wins the
advisory lock. `drain()` processes jobs until the queue is empty (used by tests and the evals).
"""

import logging
import os
import signal
import socket
import threading
from types import FrameType

from sqlalchemy.orm import Session, sessionmaker

from app.db.base import get_engine, make_session_factory
from app.jobs import queue
from app.jobs.handlers import dispatch, load_all
from app.privacy.logging import configure_logging
from app.settings import settings

log = logging.getLogger("worker")
_stop = threading.Event()
IDLE_SECONDS = 1.0
ERROR_BACKOFF_SECONDS = 5.0


def _request_stop(_signum: int, _frame: FrameType | None) -> None:
    _stop.set()


def run_one(factory: sessionmaker[Session], worker_id: str) -> bool:
    """Claim and run a single job. Returns False when the queue had nothing runnable."""
    with factory() as s, s.begin():
        job = queue.claim(s, worker_id)
    if job is None:
        return False
    try:
        dispatch(job.kind, job.payload)
    except Exception as exc:  # noqa: BLE001 - a handler failure must never kill the worker
        status = "?"
        with factory() as s, s.begin():
            status = queue.fail(s, job.id, queue.scrub_error(exc))
        log.error(
            "job_failed job_id=%s kind=%s error_type=%s -> %s",
            job.id,
            job.kind,
            type(exc).__name__,
            status,
        )
    else:
        with factory() as s, s.begin():
            queue.complete(s, job.id)
    return True


def drain(factory: sessionmaker[Session], worker_id: str = "drain", limit: int = 10_000) -> int:
    n = 0
    while n < limit and run_one(factory, worker_id):
        n += 1
    return n


def main(*, standalone: bool = True) -> None:
    """standalone=False: running as a thread inside the API process (RUN_WORKER_IN_API): the host process already
    configured logging and owns the signals."""
    if standalone:
        configure_logging()
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
        signal.signal(signal.SIGINT, _request_stop)
        signal.signal(signal.SIGTERM, _request_stop)
    load_all()  # register every job handler before the first claim
    log.info("worker started (env=%s)", settings.app_env)
    from app.llm.routing import configured_providers

    if settings.app_env != "eval" and not configured_providers() and not settings.anthropic_api_key:
        log.error("no LLM key configured (GROQ_API_KEY / GEMINI_API_KEY / ANTHROPIC_API_KEY): LLM jobs will fail")

    worker_id = f"{socket.gethostname()}:{os.getpid()}"
    scheduler = None
    if not _stop.is_set():
        from app.jobs.scheduler import start_scheduler

        engine = get_engine()
        scheduler = start_scheduler(engine)
        log.info("scheduler: %s", "leader" if scheduler else "follower")
        factory = make_session_factory(engine)
        while not _stop.is_set():
            try:
                idle = not run_one(factory, worker_id)
            except Exception as exc:  # noqa: BLE001 - the database being locked or briefly down must not kill the worker
                log.error(
                    "worker_loop_error error_type=%s: backing off %.0fs", type(exc).__name__, ERROR_BACKOFF_SECONDS
                )
                idle = False
                _stop.wait(ERROR_BACKOFF_SECONDS)
            if idle:
                _stop.wait(IDLE_SECONDS)
        if scheduler:
            scheduler[0].shutdown(wait=False)
            scheduler[1].close()
    log.info("worker stopped")


def start_in_thread() -> threading.Thread:
    """Run the worker loop beside the API (one process: half the memory of two, for small hosts)."""
    _stop.clear()
    t = threading.Thread(target=main, kwargs={"standalone": False}, name="worker", daemon=True)
    t.start()
    return t


def stop_thread(t: threading.Thread, timeout: float = 10.0) -> None:
    _stop.set()
    t.join(timeout)


if __name__ == "__main__":
    main()
