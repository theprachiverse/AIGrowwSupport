"""Regression tests from the code review: seams the earlier tests bypassed by calling functions directly."""

from datetime import UTC, datetime, timedelta

import numpy as np
import pytest
from sqlalchemy import func, select, update

from app import worker
from app.approvals import actions, executor
from app.db.models import Draft, Explainer, Job, PendingAction, Pulse, Question
from app.jobs import handlers
from app.jobs.queue import enqueue
from app.pipelines.questions import create_question
from app.pipelines.weekly.cluster import choose_labels
from app.settings import settings
from tests.api.conftest import client  # noqa: F401
from tests.pipelines.test_approvals import APPROVER, approve, ready  # noqa: F401
from tests.pipelines.test_weekly_loop import csv_path, go, reviews, write_csv  # noqa: F401


# ---- the worker really dispatches every job kind the system enqueues ----
@pytest.fixture
def wired(factory, store, allowlist, script, monkeypatch):
    """Point the handlers' default session factory and corpus at the test fixtures, then use the real worker loop."""
    import app.db.base as base
    import app.retrieval.runtime as runtime

    monkeypatch.setattr(base, "get_engine", lambda: factory.kw["bind"])
    monkeypatch.setattr(runtime, "get_store", lambda: store)
    monkeypatch.setattr(runtime, "get_allowlist", lambda: allowlist)
    monkeypatch.setattr(settings, "mcp_mode", "mock")
    return factory


def test_every_scheduled_and_api_job_kind_has_a_handler():
    handlers.load_all()
    needed = {"respond", "weekly_loop", "execute_action", "corpus_refresh", "expire_actions", "recover_stale", "noop"}
    assert needed <= set(handlers.HANDLERS)


def test_worker_runs_each_kind_through_dispatch(wired, csv_path):  # noqa: F811
    factory = wired
    with factory() as s, s.begin():
        qid = create_question(s, "What is exit load?").id
        enqueue(s, "expire_actions")
        enqueue(s, "recover_stale")
        enqueue(s, "corpus_refresh")
    write_csv(csv_path, reviews(30))
    with factory() as s, s.begin():
        enqueue(s, "weekly_loop", {"iso_year": 2026, "iso_week": 49, "force": 0})
    assert worker.drain(factory, "t") >= 5
    with factory() as s:
        assert {j.status for j in s.scalars(select(Job))} == {"done"}
        assert s.scalars(select(Draft).where(Draft.question_id == qid)).one().status in ("ready", "flagged")
        assert s.scalars(select(Pulse)).one().status == "pending_approval"
        aid = s.scalars(select(PendingAction).where(PendingAction.type == "GDOC_APPEND_PULSE")).one()
        h = aid.payload_hash
    with factory() as s, s.begin():
        actions.approve(s, aid.id, h, APPROVER)
    worker.drain(factory, "t")  # execute_action through dispatch
    with factory() as s:
        assert s.get(PendingAction, aid.id).status == "executed"


# ---- clustering survives duplicate reviews ----
def test_identical_reviews_do_not_crash_clustering():
    X = np.tile(np.eye(384, dtype=np.float32)[0], (40, 1))
    labels = choose_labels(X)
    assert len(labels) == 40 and len(set(labels.tolist())) >= 1


def test_weekly_run_with_many_duplicate_reviews_completes(factory, store, allowlist, script, csv_path):  # noqa: F811
    rows = [[f"d{i}", "2026-12-01", "2026-W49", "1", "withdraw stuck please help me now", "1"] for i in range(40)]
    write_csv(csv_path, rows)
    rid = go(factory, store, allowlist)
    with factory() as s:
        from app.db.models import WeeklyRun

        assert s.get(WeeklyRun, rid).status in ("awaiting_approval", "needs_attention")  # never "failed"


def test_pulse_header_counts_all_themes_not_just_the_top_three(factory, store, allowlist, script, csv_path):  # noqa: F811
    from app.db.models import Theme

    write_csv(csv_path, reviews(30))
    go(factory, store, allowlist)
    with factory() as s:
        n = s.scalar(select(func.count()).select_from(Theme))
        assert f"Themes: {n}" in s.scalars(select(Pulse)).one().body


# ---- executor ----
def test_recovery_measures_from_the_claim_not_from_approval(factory, ready):  # noqa: F811
    aid, h = ready["GDOC_APPEND_PULSE"]
    approve(factory, aid, h)
    long_ago = datetime.now(UTC) - timedelta(hours=3)
    with factory() as s, s.begin():  # approved long ago, but a worker claimed it just now
        s.execute(
            update(PendingAction)
            .where(PendingAction.id == aid)
            .values(status="executing", approved_at=long_ago, claimed_at=datetime.now(UTC))
        )
    assert executor.recover_stale(factory) == 0
    with factory() as s, s.begin():
        s.execute(
            update(PendingAction)
            .where(PendingAction.id == aid)
            .values(claimed_at=datetime.now(UTC) - timedelta(minutes=30))
        )
    assert executor.recover_stale(factory) == 1


def test_execute_records_the_claim_time(factory, ready):  # noqa: F811
    aid, h = ready["GDOC_APPEND_PULSE"]
    approve(factory, aid, h)
    executor.execute(aid, factory)
    with factory() as s:
        assert s.get(PendingAction, aid).claimed_at is not None


def test_retired_explainer_is_not_republished(factory, ready):  # noqa: F811
    aid, h = ready["PUBLISH_CANONICAL_EXPLAINER"]
    approve(factory, aid, h)
    with factory() as s, s.begin():
        s.execute(update(Explainer).values(status="retired"))
    assert executor.execute(aid, factory) == "failed"
    with factory() as s:
        assert s.scalars(select(Explainer)).one().status == "retired"
        from app.db.models import CanonicalChunk

        assert s.scalar(select(func.count()).select_from(CanonicalChunk)) == 0


# ---- auth ----
def test_allowed_users_are_matched_case_insensitively_and_unconfigured_client_id_fails_closed(client, monkeypatch):  # noqa: F811
    from tests.api.conftest import hdr

    monkeypatch.setattr(settings, "allowed_users", {"Support@Example.com": "support"})
    assert client.get("/queue", headers=hdr("sup")).status_code == 200
    from app.auth import google_verify

    monkeypatch.setattr(settings, "google_client_id", "")
    with pytest.raises(ValueError):
        google_verify("anything")


def test_question_left_processing_by_a_dead_worker_is_resumed_on_retry(factory, store, allowlist, script):
    from app.pipelines.response_loop import respond

    with factory() as s, s.begin():
        q = create_question(s, "What is exit load?")
        q.status = "processing"  # the worker died after claiming it
        qid = q.id
    respond(qid, factory=factory, store=store, allowlist=allowlist)
    with factory() as s:
        assert s.get(Question, qid).status == "drafted" and s.scalars(select(Draft)).one().question_id == qid
    respond(qid, factory=factory, store=store, allowlist=allowlist)  # a duplicate job is a no-op
    with factory() as s:
        assert s.scalar(select(func.count()).select_from(Draft)) == 1
