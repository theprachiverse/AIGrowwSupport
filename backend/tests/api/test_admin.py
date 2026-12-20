"""Clearing demo data: approver only, typed confirmation, corpus tables kept, one audit row left."""

from sqlalchemy import func, select

from app.db.models import AuditLog, Chunk, Draft, Question, Source, WeeklyRun
from tests.api.conftest import hdr
from tests.pipelines.test_response_loop import run


def seed(factory, store, allowlist):
    run(factory, store, allowlist)  # a question, a draft, a claim and the source/chunk it cites
    with factory() as s, s.begin():
        s.add(WeeklyRun(iso_year=2026, iso_week=49, status="awaiting_approval"))


def counts(factory):
    with factory() as s:
        return {
            m.__name__: s.scalar(select(func.count()).select_from(m))
            for m in (Question, Draft, WeeklyRun, Source, Chunk)
        }


def test_support_cannot_clear_and_a_wrong_word_changes_nothing(client, factory, store, allowlist, script):
    seed(factory, store, allowlist)
    before = counts(factory)
    assert client.post("/admin/clear-demo-data", json={"confirm": "CLEAR"}, headers=hdr("sup")).status_code == 403
    assert client.post("/admin/clear-demo-data", json={"confirm": "clear"}, headers=hdr("apr")).status_code == 400
    assert counts(factory) == before


def test_approver_clears_run_data_but_keeps_the_corpus(client, factory, store, allowlist, script):
    seed(factory, store, allowlist)
    before = counts(factory)
    assert before["Question"] and before["Draft"] and before["WeeklyRun"] and before["Source"] and before["Chunk"]
    r = client.post("/admin/clear-demo-data", json={"confirm": "CLEAR"}, headers=hdr("apr"))
    assert r.status_code == 200 and r.json()["removed"]["questions"] == 1
    after = counts(factory)
    assert (after["Question"], after["Draft"], after["WeeklyRun"]) == (0, 0, 0)
    assert (after["Source"], after["Chunk"]) == (before["Source"], before["Chunk"])
    with factory() as s:
        row = s.scalars(select(AuditLog)).one()
        assert row.action == "cleared_demo_data" and row.actor == "approver@example.com"
