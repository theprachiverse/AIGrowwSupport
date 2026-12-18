"""Phase 2: queue claim/retry/dead, concurrency, worker dispatch, scheduler helpers (impl 6 tests)."""

import threading
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import sessionmaker

from app import worker
from app.db.base import Base
from app.db.models import Job
from app.jobs import handlers, queue
from app.jobs.scheduler import acquire_leadership, build_scheduler, previous_iso_week


@pytest.fixture
def factory(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'q.db'}", connect_args={"timeout": 30})

    @event.listens_for(engine, "connect")
    def _fast(dbapi_conn, _record):  # test DB only: skip fsync (slow on Windows); locking semantics are unchanged
        dbapi_conn.execute("PRAGMA synchronous=OFF")

    Base.metadata.create_all(engine)
    return sessionmaker(engine, expire_on_commit=False)


def _enqueue(factory, kind="noop", payload=None, **kw):
    with factory() as s, s.begin():
        return queue.enqueue(s, kind, payload or {}, **kw)


def test_payload_must_be_ids_only(factory):
    with factory() as s, pytest.raises(TypeError):
        queue.enqueue(s, "respond", {"text": ["free", "text"]})
    with factory() as s, pytest.raises(ValueError):
        queue.enqueue(s, "respond", {"text": "x" * 200})


def test_claim_order_priority_then_id_and_future_jobs_wait(factory):
    low = _enqueue(factory, payload={"n": 1})
    high = _enqueue(factory, payload={"n": 2}, priority=5)
    _enqueue(factory, payload={"n": 3}, run_after=datetime.now(UTC) + timedelta(hours=1))
    with factory() as s, s.begin():
        first, second, third = queue.claim(s, "w"), queue.claim(s, "w"), queue.claim(s, "w")
    assert (first.id, second.id, third) == (high, low, None)
    assert first.payload == {"n": 2} and first.attempts == 1


def test_100_jobs_4_threads_each_processed_exactly_once(factory):
    for i in range(100):
        _enqueue(factory, payload={"i": i})
    seen: list[int] = []
    lock = threading.Lock()

    def work():
        while True:
            with factory() as s, s.begin():
                job = queue.claim(s, threading.current_thread().name)
            if job is None:
                return
            with lock:
                seen.append(job.id)
            with factory() as s, s.begin():
                queue.complete(s, job.id)

    threads = [threading.Thread(target=work, name=f"w{i}") for i in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(seen) == 100 and len(set(seen)) == 100
    with factory() as s:
        assert s.scalar(select(func.count()).select_from(Job).where(Job.status == "done")) == 100


def test_failed_job_retries_with_backoff_then_dies(factory):
    jid = _enqueue(factory, max_attempts=2)
    t0 = datetime.now(UTC)
    with factory() as s, s.begin():
        job = queue.claim(s, "w")
        assert queue.fail(s, job.id, "boom", now=t0) == "queued"
    with factory() as s:
        assert queue.claim(s, "w", now=t0) is None  # still backing off
    later = t0 + timedelta(minutes=5)
    with factory() as s, s.begin():
        job = queue.claim(s, "w", now=later)
        assert job is not None and job.attempts == 2
        assert queue.fail(s, jid, "boom", now=later) == "dead"
    with factory() as s:
        assert s.get(Job, jid).status == "dead"


def test_scrub_error_drops_free_text_characters():
    msg = queue.scrub_error(ValueError("bad <value> 'ABC' \n secret"))
    assert msg.startswith("ValueError") and "<" not in msg and "\n" not in msg


def test_stale_running_jobs_are_requeued(factory):
    _enqueue(factory)
    t0 = datetime.now(UTC)
    with factory() as s, s.begin():
        queue.claim(s, "w", now=t0)
    with factory() as s, s.begin():
        assert queue.requeue_stale(s, now=t0 + timedelta(minutes=5)) == 0
        assert queue.requeue_stale(s, now=t0 + timedelta(minutes=30)) == 1


def test_worker_runs_dummy_job_end_to_end(factory):
    jid = _enqueue(factory, "noop")
    assert worker.drain(factory) == 1
    with factory() as s:
        assert s.get(Job, jid).status == "done"


def test_worker_handler_failure_does_not_kill_the_loop_and_unknown_kind_dies(factory):
    handlers.HANDLERS["explode"] = lambda **_: (_ for _ in ()).throw(RuntimeError("kaput"))
    try:
        bad = _enqueue(factory, "explode", max_attempts=1)
        unknown = _enqueue(factory, "no_such_kind", max_attempts=1)
        ok = _enqueue(factory, "noop")
        assert worker.drain(factory) == 3
    finally:
        del handlers.HANDLERS["explode"]
    with factory() as s:
        assert s.get(Job, bad).status == "dead" and "RuntimeError" in s.get(Job, bad).last_error
        assert s.get(Job, unknown).status == "dead" and "KeyError" in s.get(Job, unknown).last_error
        assert s.get(Job, ok).status == "done"


def test_previous_iso_week_including_year_boundary():
    assert previous_iso_week(date(2026, 12, 7)) == (2026, 49)  # Monday of W50 reports on W49
    assert previous_iso_week(date(2026, 12, 9)) == (2026, 49)  # any day of the week
    assert previous_iso_week(date(2027, 1, 4)) == (2026, 53)  # 2026 has 53 ISO weeks


def test_scheduler_registers_the_four_jobs_and_sqlite_is_always_leader(factory):
    engine = factory.kw["bind"]
    sch = build_scheduler(engine)
    sch.start(paused=True)
    try:
        assert {j.id for j in sch.get_jobs()} == {
            "weekly_loop",
            "corpus_refresh",
            "expire_actions",
            "recover_stale",
        }
    finally:
        sch.shutdown(wait=False)
    conn = acquire_leadership(engine)
    assert conn is not None
    conn.close()


def test_worker_loop_survives_a_database_error(monkeypatch):
    """Found in the E2E run: 'database is locked' while claiming a job killed the worker process, so nothing was drafted."""
    import app.jobs.scheduler as scheduler_mod
    from app import worker

    calls = {"n": 0}

    def flaky_run_one(_factory, _worker_id):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("database is locked")
        worker._stop.set()  # second pass: the loop is still alive, so stop it cleanly
        return False

    monkeypatch.setattr(worker, "run_one", flaky_run_one)
    monkeypatch.setattr(worker, "load_all", lambda: None)
    monkeypatch.setattr(worker, "get_engine", lambda: None)
    monkeypatch.setattr(worker, "make_session_factory", lambda _e: None)
    monkeypatch.setattr(scheduler_mod, "start_scheduler", lambda _e: None)
    monkeypatch.setattr(worker, "ERROR_BACKOFF_SECONDS", 0.01)
    monkeypatch.setattr(worker, "configure_logging", lambda: None)
    monkeypatch.setattr(worker.signal, "signal", lambda *_a: None)
    worker._stop.clear()
    try:
        worker.main()
    finally:
        worker._stop.clear()
    assert calls["n"] == 2
