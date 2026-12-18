"""Phase 7: approval gate and executor, MCP in mock mode (impl 11 tests)."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, text, update

from app.approvals import actions, executor
from app.approvals.errors import Conflict
from app.db.models import AuditLog, CanonicalChunk, Explainer, Job, McpMockCall, PendingAction
from app.main import assert_no_worker_credentials
from app.mcp_clients import base
from app.retrieval.canonical import canonical_search
from app.settings import settings
from tests.pipelines.test_weekly_loop import csv_path, go, reviews, write_csv  # noqa: F401  (fixtures + helpers)

APPROVER = "approver@example.com"


@pytest.fixture
def ready(factory, store, allowlist, script, csv_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(settings, "mcp_mode", "mock")
    write_csv(csv_path, reviews(30))
    go(factory, store, allowlist)
    with factory() as s:
        return {a.type: (a.id, a.payload_hash) for a in s.scalars(select(PendingAction))}


def approve(factory, aid, h):
    with factory() as s, s.begin():
        actions.approve(s, aid, h, APPROVER)


def statuses(factory):
    with factory() as s:
        return {a.type: a.status for a in s.scalars(select(PendingAction))}


def test_actions_carry_a_visible_ref_marker_and_a_matching_hash(factory, ready):
    with factory() as s:
        for a in s.scalars(select(PendingAction)):
            assert a.payload_hash == actions.action_hash(a.type, a.target, a.payload)
            if a.type != "PUBLISH_CANONICAL_EXPLAINER":
                assert f"ref: A-{a.id}" in str(a.payload)
        gm = s.scalars(select(PendingAction).where(PendingAction.type == "GMAIL_DRAFT_PULSE")).one()
        assert gm.target["to"] == "env:GMAIL_PULSE_TO"  # no address stored


def test_approving_one_action_runs_exactly_that_one(factory, ready):
    aid, h = ready["GDOC_APPEND_PULSE"]
    approve(factory, aid, h)
    with factory() as s:
        assert s.scalar(select(func.count()).select_from(Job).where(Job.kind == "execute_action")) == 1
    assert executor.execute(aid, factory) == "executed"
    with factory() as s:
        calls = s.scalars(select(McpMockCall)).all()
        assert [(c.action_id, c.server, c.tool) for c in calls] == [(aid, "google_docs", "google_docs_append_text")]
        assert f"ref: A-{aid}" in calls[0].args["text"]
        done = s.get(PendingAction, aid)
        assert (done.status, done.external_ref, done.approved_by) == ("executed", f"mock-{aid}", APPROVER)
    st = statuses(factory)
    assert st["GDOC_APPEND_PULSE"] == "executed"
    assert {v for k, v in st.items() if k != "GDOC_APPEND_PULSE"} == {"awaiting_approval"}  # no cascade


def test_wrong_hash_is_a_conflict_with_no_state_change_and_no_job(factory, ready):
    aid, _ = ready["GDOC_APPEND_PULSE"]
    with pytest.raises(Conflict):
        approve(factory, aid, "0" * 64)
    with factory() as s:
        assert s.get(PendingAction, aid).status == "awaiting_approval"
        assert s.scalar(select(func.count()).select_from(Job)) == 0


def test_double_approval_is_a_conflict_and_one_mcp_call(factory, ready):
    aid, h = ready["GMAIL_DRAFT_PULSE"]
    approve(factory, aid, h)
    with pytest.raises(Conflict):
        approve(factory, aid, h)
    assert executor.execute(aid, factory) == "executed"
    assert executor.execute(aid, factory) == "skipped"  # a duplicate job does nothing
    with factory() as s:
        assert s.scalar(select(func.count()).select_from(McpMockCall)) == 1
        assert s.scalar(select(func.count()).select_from(Job).where(Job.kind == "execute_action")) == 1


def test_gmail_creates_a_draft_to_configured_recipients(factory, ready, monkeypatch):
    monkeypatch.setattr(settings, "gmail_pulse_to", ["growth@example.com"])
    aid, h = ready["GMAIL_DRAFT_PULSE"]
    approve(factory, aid, h)
    executor.execute(aid, factory)
    with factory() as s:
        c = s.scalars(select(McpMockCall)).one()
        assert (c.server, c.tool, c.args["to"]) == ("gmail", "gmail_create_draft", "<1 recipients>")
        assert "growth@example.com" not in str(c.args)


def test_gmail_without_recipients_fails_without_calling_mcp(factory, ready, monkeypatch):
    monkeypatch.setattr(settings, "gmail_pulse_to", [])
    aid, h = ready["GMAIL_DRAFT_PULSE"]
    approve(factory, aid, h)
    assert executor.execute(aid, factory) == "failed"
    with factory() as s:
        assert (
            s.get(PendingAction, aid).error == "ValueError"
            and s.scalar(select(func.count()).select_from(McpMockCall)) == 0
        )


def test_tampering_after_approval_is_refused_and_voids_the_approval(factory, ready):
    aid, h = ready["GDOC_APPEND_PULSE"]
    approve(factory, aid, h)
    with factory() as s, s.begin():
        s.execute(
            text("UPDATE pending_actions SET payload = :p WHERE id = :i"), {"p": '{"text": "tampered"}', "i": aid}
        )
    assert executor.execute(aid, factory) == "hash_mismatch"
    with factory() as s:
        a = s.get(PendingAction, aid)
        assert a.status == "awaiting_approval" and a.approved_hash is None and "changed" in a.error
        assert s.scalar(select(func.count()).select_from(McpMockCall)) == 0


def test_stale_executing_action_goes_to_needs_verification_never_retried(factory, ready):
    aid, h = ready["GDOC_APPEND_PULSE"]
    approve(factory, aid, h)
    with factory() as s, s.begin():  # simulate a worker that claimed it and died
        s.execute(
            update(PendingAction)
            .where(PendingAction.id == aid)
            .values(status="executing", claimed_at=datetime.now(UTC) - timedelta(minutes=30))
        )
    assert executor.recover_stale(factory) == 1
    assert statuses(factory)["GDOC_APPEND_PULSE"] == "needs_verification"
    assert executor.execute(aid, factory) == "skipped"  # not re-claimable
    with factory() as s:
        assert s.scalar(select(func.count()).select_from(McpMockCall)) == 0
    assert executor.recover_stale(factory) == 0


def test_recent_executing_action_is_left_alone(factory, ready):
    aid, h = ready["GDOC_APPEND_PULSE"]
    approve(factory, aid, h)
    with factory() as s, s.begin():
        s.execute(update(PendingAction).where(PendingAction.id == aid).values(status="executing"))
    assert executor.recover_stale(factory) == 0


def test_unknown_outcome_from_the_server_needs_verification(factory, ready, monkeypatch):
    monkeypatch.setattr(settings, "mcp_mode", "live")

    def boom(*_a, **_k):
        raise TimeoutError

    monkeypatch.setattr(base.asyncio, "run", boom)
    aid, h = ready["GDOC_APPEND_PULSE"]
    approve(factory, aid, h)
    assert executor.execute(aid, factory) == "needs_verification"
    with factory() as s:
        assert s.get(PendingAction, aid).error == "MCPUnknownOutcome"


def test_reject_and_expire(factory, ready):
    aid, h = ready["GDOC_APPEND_EXPLAINER"]
    with factory() as s, s.begin():
        actions.reject(s, aid, APPROVER)
    with pytest.raises(Conflict), factory() as s, s.begin():
        actions.approve(s, aid, h, APPROVER)  # a rejected action cannot be approved afterwards
    with factory() as s, s.begin():
        s.execute(
            update(PendingAction)
            .where(PendingAction.type == "GMAIL_DRAFT_PULSE")
            .values(created_at=datetime.now(UTC) - timedelta(days=9))
        )
        assert actions.expire_stale(s) == 1
    st = statuses(factory)
    assert st["GDOC_APPEND_EXPLAINER"] == "rejected" and st["GMAIL_DRAFT_PULSE"] == "expired"
    assert st["GDOC_APPEND_PULSE"] == "awaiting_approval"
    with factory() as s:
        assert {a.action for a in s.scalars(select(AuditLog).where(AuditLog.entity == "pending_action"))} >= {
            "created",
            "rejected",
            "expired",
        }


def test_publishing_makes_the_explainer_searchable_by_the_response_loop(factory, ready, script):
    aid, h = ready["PUBLISH_CANONICAL_EXPLAINER"]
    with factory() as s:
        assert canonical_search(s, [1.0] + [0.0] * 383) == []  # nothing published yet
    approve(factory, aid, h)
    assert executor.execute(aid, factory) == "executed"
    with factory() as s:
        ex = s.scalars(select(Explainer)).one()
        assert ex.status == "published" and ex.published_at is not None
        assert s.scalar(select(func.count()).select_from(CanonicalChunk)) == len(ex.bullets)
        assert canonical_search(s, [1.0] + [0.0] * 383)[0].explainer_id == ex.id
        assert s.scalar(select(func.count()).select_from(McpMockCall)) == 0  # internal write, no MCP


def test_api_process_refuses_worker_credentials():
    assert_no_worker_credentials({})
    with pytest.raises(RuntimeError, match="GOOGLE_REFRESH_TOKEN"):
        assert_no_worker_credentials({"GOOGLE_REFRESH_TOKEN": "x"})
