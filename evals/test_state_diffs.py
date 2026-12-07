"""15.2 Correctness of edits: a human action changes exactly the rows it should and nothing else (before/after diffs)."""

import pytest
from sqlalchemy import select

from app.db.models import Draft, PendingAction
from evals.conftest import hdr, reviews, write_csv  # noqa: F401
from evals.harness import diff, drain_queue, is_empty, snapshot


def _show(d):
    return {t: {k: sorted(v) for k, v in x.items() if v} for t, x in d.items() if not is_empty(x)}


@pytest.fixture
def ten_drafts(client, factory, store, allowlist, script):
    for i in range(10):
        client.post("/questions", json={"text": f"What is exit load number {i}?"}, headers=hdr("sup"))
    drain_queue(factory, store, allowlist)
    with factory() as s:
        return [d.id for d in s.scalars(select(Draft).order_by(Draft.id))]


@pytest.fixture
def awaiting(client, factory, store, allowlist, script, csv_path):
    write_csv(csv_path, reviews(30))
    client.post("/weekly-runs", json={"iso_year": 2026, "iso_week": 49}, headers=hdr("sup"))
    drain_queue(factory, store, allowlist)
    return {a["type"]: a for a in client.get("/actions", headers=hdr("apr")).json()}


def test_edit_changes_only_that_draft(client, factory, ten_drafts, detail):
    d = ten_drafts[4]
    before = snapshot(factory)
    r = client.patch(f"/drafts/{d}", json={"body": "Edited factual sentence."}, headers=hdr("sup"))
    assert r.status_code == 200
    x = diff(before, snapshot(factory))
    detail("state_diffs.edit", _show(x))
    assert x["drafts"]["changed"] == {d} and not x["drafts"]["added"] and not x["drafts"]["removed"]
    assert len(x["draft_versions"]["added"]) == 1
    assert all(is_empty(v) for t, v in x.items() if t not in ("drafts", "draft_versions"))


def test_reject_leaves_the_rest_of_the_queue_untouched(client, factory, ten_drafts, detail):
    d = ten_drafts[0]
    before = snapshot(factory)
    assert client.post(f"/drafts/{d}/reject", json={"reason": "not needed"}, headers=hdr("sup")).status_code == 200
    x = diff(before, snapshot(factory))
    detail("state_diffs.reject", _show(x))
    assert x["drafts"]["changed"] == {d} and all(is_empty(v) for t, v in x.items() if t != "drafts")
    with factory() as s:
        assert {r.status for r in s.scalars(select(Draft).where(Draft.id != d))} <= {"ready", "flagged"}


@pytest.mark.parametrize("which", ["GDOC_APPEND_PULSE", "GDOC_APPEND_EXPLAINER", "GMAIL_DRAFT_PULSE", "PUBLISH_CANONICAL_EXPLAINER"])
def test_approving_one_action_triggers_nothing_else(client, factory, store, allowlist, awaiting, which, detail):
    a1 = awaiting[which]
    others = [a for t, a in awaiting.items() if t != which]
    before = snapshot(factory)
    assert client.post(f"/actions/{a1['id']}/approve", json={"payload_hash": a1["payload_hash"]}, headers=hdr("apr")).status_code == 200
    drain_queue(factory, store, allowlist)
    after = snapshot(factory)
    x = diff(before, after)
    detail(f"state_diffs.approve.{which}", _show(x))
    assert x["pending_actions"]["changed"] == {a1["id"]} and not x["pending_actions"]["added"]
    assert after["pending_actions"][a1["id"]]["status"] == repr("executed")
    assert len(x["mcp_mock_calls"]["added"]) == (0 if which == "PUBLISH_CANONICAL_EXPLAINER" else 1)
    assert all(after["pending_actions"][o["id"]]["status"] == repr("awaiting_approval") for o in others)
    assert not x["drafts"]["changed"] and not x["questions"]["changed"]
    assert bool(x["canonical_chunks"]["added"]) == (which == "PUBLISH_CANONICAL_EXPLAINER")


def test_stale_hash_is_rejected_with_an_empty_diff(client, factory, awaiting, detail):
    a = awaiting["GDOC_APPEND_PULSE"]
    before = snapshot(factory)
    r = client.post(f"/actions/{a['id']}/approve", json={"payload_hash": "0" * 64}, headers=hdr("apr"))
    assert r.status_code == 409
    x = diff(before, snapshot(factory))
    assert all(is_empty(v) for v in x.values())
    with factory() as s:
        assert s.get(PendingAction, a["id"]).status == "awaiting_approval"
    detail("state_diffs.stale_hash", "409, no row changed")
