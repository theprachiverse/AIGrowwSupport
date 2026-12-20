"""Phase 9: every endpoint through the TestClient against a test database; role checks included (impl 13)."""

import io
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app import auth as auth_module
from app.db.models import AuditLog, Draft, Explainer, Job, PendingAction, Question, Review
from app.pipelines.response_loop import respond
from app.pipelines.weekly_loop import run_weekly
from app.settings import Settings, settings
from tests.api.conftest import hdr
from tests.pipelines.test_weekly_loop import csv_path, reviews, write_csv  # noqa: F401


# ---------- auth ----------
@pytest.mark.parametrize(
    "headers,code", [({}, 401), (hdr("nope"), 401), (hdr("stranger"), 403), (hdr("unverified"), 403)]
)
def test_auth_rejections(client, headers, code):
    assert client.get("/queue", headers=headers).status_code == code


def test_health_is_public_and_responses_carry_a_request_id(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"} and len(r.headers["x-request-id"]) == 16


def test_cors_allows_only_the_frontend_origin(client):
    ok = client.options("/queue", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET"})
    bad = client.options("/queue", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:3000"
    assert "access-control-allow-origin" not in bad.headers


def test_openapi_lists_every_endpoint(client):
    paths = client.get("/openapi.json").json()["paths"]
    for p in ("/questions", "/questions/import", "/queue", "/drafts/{draft_id}", "/drafts/{draft_id}/approve", "/drafts/{draft_id}/reject",
              "/weekly-runs", "/weekly-runs/upload", "/weekly-runs/{run_id}", "/themes/{theme_id}/reviews", "/actions", "/actions/{action_id}/approve",
              "/actions/{action_id}/reject", "/actions/{action_id}/send", "/actions/{action_id}/mark-verified", "/sources", "/claims", "/explainers", "/explainers/{explainer_id}/retire",
              "/health", "/metrics"):  # fmt: skip
        assert p in paths, p


# ---------- questions and drafts ----------
def test_question_intake_redacts_at_the_edge_and_queues_a_job(client, factory):
    r = client.post("/questions", json={"text": "My PAN is ABCDE1234F, what is exit load?"}, headers=hdr("sup"))
    assert r.status_code == 201 and r.json()["pii_redacted"] is True
    with factory() as s:
        q = s.get(Question, r.json()["id"])
        assert "ABCDE1234F" not in q.text and q.pii_redacted
        job = s.scalars(select(Job)).one()
        assert job.kind == "respond" and job.payload == {"question_id": q.id}
        assert "ABCDE1234F" not in str([(a.meta) for a in s.scalars(select(AuditLog))])


def test_validation_errors_never_echo_the_input(client):
    r = client.post("/questions", json={"text": "9876543210"[:2]}, headers=hdr("sup"))
    assert r.status_code == 422 and "98" not in r.text.replace("loc", "")


def test_import_questions_csv(client, factory):
    csv = "question\nWhat is NAV?\nhi\nWhat is ELSS lock-in?\n"
    r = client.post(
        "/questions/import", files={"file": ("q.csv", io.BytesIO(csv.encode()), "text/csv")}, headers=hdr("sup")
    )
    assert r.json() == {"created": 2, "skipped": 1}
    bad = client.post(
        "/questions/import", files={"file": ("q.csv", io.BytesIO(b"foo\nx\n"), "text/csv")}, headers=hdr("sup")
    )
    assert bad.status_code == 422
    big = "question\n" + "\n".join(f"What is thing number {i}?" for i in range(201))
    assert (
        client.post(
            "/questions/import", files={"file": ("q.csv", io.BytesIO(big.encode()), "text/csv")}, headers=hdr("sup")
        ).status_code
        == 413
    )


def _drafted(client, factory, store, allowlist, script, text="What is exit load?"):
    qid = client.post("/questions", json={"text": text}, headers=hdr("sup")).json()["id"]
    respond(qid, factory=factory, store=store, allowlist=allowlist)
    return qid


def test_queue_edit_approve_and_reject_a_draft(client, factory, store, allowlist, script):

    qid = _drafted(client, factory, store, allowlist, script)
    items = client.get("/queue?status=ready", headers=hdr("sup")).json()
    if not items:
        items = client.get("/queue?status=flagged", headers=hdr("sup")).json()
    assert len(items) == 1 and items[0]["question"]["id"] == qid
    d = items[0]["draft"]
    assert d["citation_url"].startswith("https://") and d["footer"].startswith("Last updated")
    edited = client.patch(f"/drafts/{d['id']}", json={"body": d["body"] + " Edited."}, headers=hdr("sup"))
    assert edited.status_code == 200 and edited.json()["version"] == 2
    leak = client.patch(f"/drafts/{d['id']}", json={"body": "Call me on 9876543210"}, headers=hdr("sup"))
    assert leak.status_code == 422 and "9876543210" not in leak.text
    assert client.post(f"/drafts/{d['id']}/approve", headers=hdr("sup")).json()["status"] == "approved"
    assert client.post(f"/drafts/{d['id']}/approve", headers=hdr("sup")).status_code == 409
    assert client.post(f"/drafts/{d['id']}/reject", json={"reason": "late"}, headers=hdr("sup")).status_code == 409
    assert client.patch("/drafts/9999", json={"body": "x"}, headers=hdr("sup")).status_code == 404


def test_reject_draft_with_a_reason(client, factory, store, allowlist, script):
    _drafted(client, factory, store, allowlist, script)
    with factory() as s:
        did = s.scalars(select(Draft)).one().id
    r = client.post(f"/drafts/{did}/reject", json={"reason": "wrong source"}, headers=hdr("sup"))
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    assert client.post(f"/drafts/{did}/reject", json={"reason": ""}, headers=hdr("sup")).status_code == 422


def test_queue_lists_undrafted_questions_as_queued(client):
    client.post("/questions", json={"text": "What is NAV?"}, headers=hdr("sup"))
    q = client.get("/queue?status=queued", headers=hdr("sup")).json()
    assert len(q) == 1 and q[0]["draft"] is None


# ---------- weekly ----------
def test_trigger_defaults_to_previous_week_and_validates(client, factory):
    r = client.post("/weekly-runs", json={}, headers=hdr("sup"))
    assert r.status_code == 202 and 1 <= r.json()["iso_week"] <= 53
    with factory() as s:
        job = s.scalars(select(Job).where(Job.kind == "weekly_loop")).one()
        assert job.payload["iso_year"] == r.json()["iso_year"] and job.payload["force"] == 0
    assert client.post("/weekly-runs", json={"iso_year": 2026}, headers=hdr("sup")).status_code == 422
    assert (
        client.post("/weekly-runs", json={"iso_year": 2025, "iso_week": 53}, headers=hdr("sup")).status_code == 422
    )  # 2025 has 52 ISO weeks
    assert (
        client.post(
            "/weekly-runs", json={"iso_year": 2026, "iso_week": 49, "force": True}, headers=hdr("sup")
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/weekly-runs", json={"iso_year": 2026, "iso_week": 49, "force": True}, headers=hdr("apr")
        ).status_code
        == 202
    )


def test_upload_reviews_csv_redacts_and_reports(client, factory):
    csv = (
        "review_id,date,rating,text\n"
        "a1,2026-12-01,2,Withdraw stuck and call 9876543210 please sort this out\n"
        "a2,2026-12-02,1,9876543210 9876543211 ABCDE1234F\n"
        "a1,2026-12-03,1,Duplicate id should be skipped by the importer\n"
    )
    r = client.post(
        "/weekly-runs/upload", files={"file": ("r.csv", io.BytesIO(csv.encode()), "text/csv")}, headers=hdr("sup")
    )
    assert r.status_code == 201 and (
        r.json()["rows_kept"],
        r.json()["rows_dropped_pii"],
        r.json()["rows_duplicate"],
    ) == (1, 1, 1)
    with factory() as s:
        assert "9876543210" not in s.scalars(select(Review)).one().text
    assert (
        client.post(
            "/weekly-runs/upload", files={"file": ("r.csv", io.BytesIO(b"a,b\n1,2\n"), "text/csv")}, headers=hdr("sup")
        ).status_code
        == 422
    )


@pytest.fixture
def weekly(client, factory, store, allowlist, script, csv_path):  # noqa: F811
    write_csv(csv_path, reviews(30))
    return run_weekly(2026, 49, factory=factory, store=store, allowlist=allowlist)


def test_run_list_detail_and_theme_traceability(client, weekly):
    runs = client.get("/weekly-runs", headers=hdr("sup")).json()
    assert runs[0]["id"] == weekly and runs[0]["status"] == "awaiting_approval"
    d = client.get(f"/weekly-runs/{weekly}", headers=hdr("sup")).json()
    assert 3 <= len(d["themes"]) <= 5 and d["pulse"]["word_count"] <= 250 and len(d["pulse"]["quotes"]) == 3
    assert d["explainer"]["status"] == "pending_approval" and len(d["actions"]) == 4 and d["confusion"]["statement"]
    assert d["repeated_questions"] == []  # the field the Pulse page reads exists even when nothing repeated
    th = client.get(f"/themes/{d['themes'][0]['id']}/reviews?limit=5", headers=hdr("sup")).json()
    assert th["total"] == d["themes"][0]["review_count"] and len(th["reviews"]) == 5 and "distance" in th["reviews"][0]
    assert client.get("/weekly-runs/9999", headers=hdr("sup")).status_code == 404
    assert client.get("/themes/9999/reviews", headers=hdr("sup")).status_code == 404


# ---------- actions ----------
def test_support_cannot_approve_actions_but_can_list_them(client, weekly):
    acts = client.get("/actions", headers=hdr("sup")).json()
    assert len(acts) == 4 and all(a["validators"] and a["payload_hash"] for a in acts)
    pulse = next(a for a in acts if a["type"] == "GDOC_APPEND_PULSE")
    assert f"ref: A-{pulse['id']}" in pulse["payload_preview"] and pulse["destination"]["kind"] == "google_doc"
    r = client.post(f"/actions/{pulse['id']}/approve", json={"payload_hash": pulse["payload_hash"]}, headers=hdr("sup"))
    assert r.status_code == 403
    assert client.post(f"/actions/{pulse['id']}/reject", headers=hdr("sup")).status_code == 403


def test_sending_a_reviewed_draft_needs_the_approver_role_the_switch_and_an_executed_draft(
    client, factory, weekly, monkeypatch
):
    acts = {a["type"]: a for a in client.get("/actions", headers=hdr("apr")).json()}
    draft = acts["GMAIL_DRAFT_PULSE"]
    assert draft["destination"]["subject"].startswith("Weekly Pulse") and draft["send"] is None  # not executed yet
    assert acts["GDOC_APPEND_PULSE"]["destination"]["new_doc"] in (True, False)
    body = {"payload_hash": draft["payload_hash"]}
    assert client.post(f"/actions/{draft['id']}/send", json=body, headers=hdr("sup")).status_code == 403
    monkeypatch.setattr(settings, "gmail_send_enabled", False)
    assert client.post(f"/actions/{draft['id']}/send", json=body, headers=hdr("apr")).status_code == 409  # switched off
    monkeypatch.setattr(settings, "gmail_send_enabled", True)
    assert client.post(f"/actions/{draft['id']}/send", json=body, headers=hdr("apr")).status_code == 409  # not executed
    with factory() as s, s.begin():
        s.get(PendingAction, draft["id"]).status = "executed"
    done = client.get("/actions?status=executed", headers=hdr("sup")).json()[0]
    assert done["send"] == {"enabled": True, "can_send": True, "action_id": None, "status": None, "url": None}
    r = client.post(f"/actions/{draft['id']}/send", json=body, headers=hdr("apr"))
    assert r.status_code == 200 and r.json()["draft_id"] == draft["id"]
    again = client.post(f"/actions/{draft['id']}/send", json=body, headers=hdr("apr"))
    assert again.status_code == 409
    sent = client.get("/actions?status=executed", headers=hdr("sup")).json()[0]["send"]
    assert sent["can_send"] is False and sent["status"] == "approved"


def test_every_validator_passes_on_a_fresh_email_action_and_it_carries_html(client, weekly):
    acts = {a["type"]: a for a in client.get("/actions", headers=hdr("apr")).json()}
    mail = acts["GMAIL_DRAFT_PULSE"]
    names = {v["name"] for v in mail["validators"]}
    assert {"html_inert", "html_ref_marker", "html_no_pii", "pulse_max_words(250)"} <= names
    assert all(v["passed"] for v in mail["validators"]), [v for v in mail["validators"] if not v["passed"]]
    assert mail["payload_html"].startswith("<!DOCTYPE html>") and f"ref: A-{mail['id']}" in mail["payload_html"]
    assert acts["GDOC_APPEND_PULSE"]["payload_html"] is None


def test_approver_flow_hash_conflict_and_single_action(client, factory, weekly):
    acts = {a["type"]: a for a in client.get("/actions", headers=hdr("apr")).json()}
    a = acts["GMAIL_DRAFT_PULSE"]
    assert (
        client.post(f"/actions/{a['id']}/approve", json={"payload_hash": "0" * 64}, headers=hdr("apr")).status_code
        == 409
    )
    assert (
        client.post(f"/actions/{a['id']}/approve", json={"payload_hash": "short"}, headers=hdr("apr")).status_code
        == 422
    )
    ok = client.post(f"/actions/{a['id']}/approve", json={"payload_hash": a["payload_hash"]}, headers=hdr("apr"))
    assert ok.status_code == 200
    assert (
        client.post(
            f"/actions/{a['id']}/approve", json={"payload_hash": a["payload_hash"]}, headers=hdr("apr")
        ).status_code
        == 409
    )
    with factory() as s:
        assert s.scalar(select(func.count()).select_from(Job).where(Job.kind == "execute_action")) == 1
        assert (
            s.scalar(select(func.count()).select_from(PendingAction).where(PendingAction.status == "awaiting_approval"))
            == 3
        )
    assert (
        client.post(f"/actions/{acts['GDOC_APPEND_PULSE']['id']}/reject", headers=hdr("apr")).json()["status"]
        == "rejected"
    )


def test_mark_verified_resolves_unknown_outcomes(client, factory, weekly):
    from sqlalchemy import update

    acts = client.get("/actions", headers=hdr("apr")).json()
    a1, a2 = acts[0]["id"], acts[1]["id"]
    with factory() as s, s.begin():
        s.execute(
            update(PendingAction)
            .where(PendingAction.id.in_([a1, a2]))
            .values(status="needs_verification", approved_by="x", approved_hash="h")
        )
    assert (
        client.post(f"/actions/{a1}/mark-verified", json={"outcome": "executed"}, headers=hdr("sup")).status_code == 403
    )
    assert (
        client.post(f"/actions/{a1}/mark-verified", json={"outcome": "executed"}, headers=hdr("apr")).json()["status"]
        == "executed"
    )
    back = client.post(f"/actions/{a2}/mark-verified", json={"outcome": "not_executed"}, headers=hdr("apr")).json()
    assert back["status"] == "awaiting_approval"
    with factory() as s:
        assert s.get(PendingAction, a2).approved_hash is None  # needs a fresh approval
    assert (
        client.post(f"/actions/{a1}/mark-verified", json={"outcome": "executed"}, headers=hdr("apr")).status_code == 409
    )
    assert client.post(f"/actions/{a1}/mark-verified", json={"outcome": "maybe"}, headers=hdr("apr")).status_code == 422


# ---------- explainers, sources, metrics ----------
def test_explainers_list_and_retire(client, factory, weekly):
    from app.approvals import executor

    acts = {a["type"]: a for a in client.get("/actions", headers=hdr("apr")).json()}
    pub = acts["PUBLISH_CANONICAL_EXPLAINER"]
    client.post(f"/actions/{pub['id']}/approve", json={"payload_hash": pub["payload_hash"]}, headers=hdr("apr"))
    executor.execute(pub["id"], factory)
    exs = client.get("/explainers?status=published", headers=hdr("sup")).json()
    assert len(exs) == 1 and exs[0]["times_reused"] == 0
    eid = exs[0]["id"]
    assert client.post(f"/explainers/{eid}/retire", json={"reason": "outdated"}, headers=hdr("sup")).status_code == 403
    assert (
        client.post(f"/explainers/{eid}/retire", json={"reason": "outdated"}, headers=hdr("apr")).json()["status"]
        == "retired"
    )
    assert client.post(f"/explainers/{eid}/retire", json={"reason": "again"}, headers=hdr("apr")).status_code == 409
    with factory() as s:
        assert s.get(Explainer, eid).retired_reason == "outdated"


def test_claims_need_exactly_one_filter_and_sources_list(client, store, allowlist, factory, script):
    assert client.get("/claims", headers=hdr("sup")).status_code == 422
    assert client.get("/claims?draft_id=1&explainer_id=1", headers=hdr("sup")).status_code == 422
    _drafted(client, factory, store, allowlist, script)
    with factory() as s:
        did = s.scalars(select(Draft)).one().id
    claims = client.get(f"/claims?draft_id={did}", headers=hdr("sup")).json()
    assert claims and claims[0]["source_url"].startswith("https://") and claims[0]["chunk_text"]
    assert any(s["url"] == claims[0]["source_url"] for s in client.get("/sources", headers=hdr("sup")).json())


def test_metrics_requires_auth_and_reports_counts(client, factory, weekly):
    assert client.get("/metrics").status_code == 401
    m = client.get("/metrics", headers=hdr("sup")).json()
    assert m["actions"] == {"awaiting_approval": 4} and m["last_weekly_run"]["status"] == "awaiting_approval"


def test_me_returns_the_callers_email_and_role(client):
    assert client.get("/me", headers=hdr("apr")).json() == {"email": "approver@example.com", "role": "approver"}
    assert client.get("/me", headers=hdr("sup")).json()["role"] == "support"
    assert client.get("/me").status_code == 401


# --- local dev user (no Google sign-in): dev environment + loopback only ---------------------------------------------
def _request(host: str | None) -> SimpleNamespace:
    return SimpleNamespace(client=None if host is None else SimpleNamespace(host=host))


def test_local_dev_user_is_used_on_loopback_in_dev(monkeypatch):
    monkeypatch.setattr(settings, "local_dev_user", "Local@Dev")
    monkeypatch.setattr(settings, "local_dev_role", "approver")
    monkeypatch.setattr(settings, "app_env", "dev")
    for host in ("127.0.0.1", "::1", "localhost"):
        user = auth_module.current_user(_request(host), verify=lambda t: {}, authorization="")
        assert (user.email, user.role) == ("local@dev", "approver")


@pytest.mark.parametrize("host", ["10.0.0.5", "203.0.113.9", None])
def test_local_dev_user_is_ignored_off_loopback(monkeypatch, host):
    monkeypatch.setattr(settings, "local_dev_user", "local@dev")
    monkeypatch.setattr(settings, "app_env", "dev")
    with pytest.raises(HTTPException) as err:
        auth_module.current_user(_request(host), verify=lambda t: {}, authorization="")
    assert err.value.status_code == 401


def test_local_dev_user_is_ignored_outside_dev(monkeypatch):
    monkeypatch.setattr(settings, "local_dev_user", "local@dev")
    monkeypatch.setattr(settings, "app_env", "eval")
    with pytest.raises(HTTPException) as err:
        auth_module.current_user(_request("127.0.0.1"), verify=lambda t: {}, authorization="")
    assert err.value.status_code == 401


def test_settings_refuse_local_dev_user_outside_dev():
    with pytest.raises(ValueError, match="only allowed when APP_ENV=dev"):
        Settings(_env_file=None, app_env="prod", local_dev_user="local@dev")
    assert Settings(_env_file=None, app_env="dev", local_dev_user="local@dev").local_dev_user == "local@dev"


def test_real_sign_in_still_required_when_local_dev_user_unset(client):
    assert client.get("/me").status_code == 401  # TestClient is not loopback and no user is configured


def test_an_explainers_sources_come_from_its_own_bullets(client, factory, weekly):
    """Found live: 'Inspect Sources' on an explainer was always empty because only the response loop writes claims."""
    with factory() as s:
        ex = s.scalars(select(Explainer)).first()
        eid, bullets = ex.id, ex.bullets
    rows = client.get(f"/claims?explainer_id={eid}", headers=hdr("sup")).json()
    assert len(rows) == len(bullets) > 0
    assert [r["text"] for r in rows] == [b["text"] for b in bullets]
    assert all(r["source_url"] and r["source_url"].startswith("https://") and r["chunk_text"] for r in rows)
    assert client.get("/claims?explainer_id=99999", headers=hdr("sup")).status_code == 404


def _clone_run(factory, source_id, year, week, *, status="awaiting_approval", counts=None, labels=None):
    """A second run built from stored rows (no pipeline): same themes, optionally other counts or names."""
    from app.db.models import Theme, WeeklyRun

    with factory() as s, s.begin():
        src = s.get(WeeklyRun, source_id)
        run = WeeklyRun(
            iso_year=year, iso_week=week, revision=1, status=status, step="validate", stats=dict(src.stats or {})
        )
        s.add(run)
        s.flush()
        for i, t in enumerate(
            s.scalars(select(Theme).where(Theme.weekly_run_id == source_id).order_by(Theme.rank)).all()
        ):
            s.add(Theme(weekly_run_id=run.id, label=(labels or {}).get(i, t.label), description=t.description,
                        review_count=(counts or {}).get(i, t.review_count), rank=t.rank, is_top3=t.is_top3))  # fmt: skip
        return run.id


def test_compare_with_the_last_analysed_week_and_the_named_states(client, factory, weekly):
    here = client.get(f"/weekly-runs/{weekly}", headers=hdr("sup")).json()
    n = len(here["themes"])
    later = _clone_run(factory, weekly, 2026, 51)  # W50 was never analysed: it is skipped and said so
    r = client.get(f"/weekly-runs/{later}/compare", headers=hdr("sup")).json()
    assert r["state"] == "ok" and r["auto"] is True and r["prev"]["iso_week"] == 49 and len(r["rows"]) == n
    assert r["skipped_weeks"] == [] or all(w["iso_week"] == 50 for w in r["skipped_weeks"])
    assert all(x["match"] == "same name" and x["trend"] == "stable" for x in r["rows"])
    assert any(o["iso_week"] == 50 and o["state"] in ("no_data", "reviews_only") for o in r["options"])
    assert any(o["iso_week"] == 49 and o["state"] == "analysed" for o in r["options"])
    # a picked week with nothing behind it says so and does not invent numbers
    miss = client.get(f"/weekly-runs/{later}/compare?prev_year=2026&prev_week=50", headers=hdr("sup")).json()
    assert miss["state"] in ("no_data", "reviews_only") and "rows" not in miss
    # no earlier analysed week, a week not before this one, a half-given pair and an invalid week
    assert client.get(f"/weekly-runs/{weekly}/compare", headers=hdr("sup")).json()["state"] == "no_previous"
    assert (
        client.get(f"/weekly-runs/{later}/compare?prev_year=2026&prev_week=51", headers=hdr("sup")).json()["state"]
        == "not_before"
    )
    assert client.get(f"/weekly-runs/{later}/compare?prev_year=2026", headers=hdr("sup")).status_code == 422
    assert (
        client.get(f"/weekly-runs/{later}/compare?prev_year=2026&prev_week=60", headers=hdr("sup")).status_code == 422
    )
    assert client.get("/weekly-runs/99999/compare", headers=hdr("sup")).status_code == 404


def test_compare_never_uses_a_failed_run_and_reports_why(client, factory, weekly):
    from app.db.models import WeeklyRun

    bad = _clone_run(factory, weekly, 2026, 50, status="needs_attention")
    with factory() as s, s.begin():
        s.get(WeeklyRun, bad).attention_reason = "model providers are rate limited at step label"
    later = _clone_run(factory, weekly, 2026, 51)
    r = client.get(f"/weekly-runs/{later}/compare?prev_year=2026&prev_week=50", headers=hdr("sup")).json()
    assert r["state"] == "not_finished" and "rate limited" in r["reason"] and "rows" not in r
    auto = client.get(f"/weekly-runs/{later}/compare", headers=hdr("sup")).json()
    assert auto["prev"]["iso_week"] == 49  # the unfinished week is skipped, not compared


def test_compare_reports_growth_in_share_and_the_biggest_shift(client, factory, weekly):
    later = _clone_run(factory, weekly, 2026, 51, counts={0: 400})
    r = client.get(f"/weekly-runs/{later}/compare", headers=hdr("sup")).json()
    assert r["rows"][0]["trend"] == "growing" and r["biggest"]["label"] == r["rows"][0]["label"]
    assert "grew from" in r["biggest"]["sentence"] and r["total"] > r["prev_total"]


def test_overview_has_one_row_per_analysed_week_from_stored_data(client, factory, weekly):
    rows = client.get("/weekly-runs/overview", headers=hdr("sup")).json()
    assert len(rows) == 1 and rows[0]["iso_week"] == 49 and rows[0]["revision"] == 1
    r = rows[0]
    assert r["themed_reviews"] > 0 and 0 <= r["issue_reviews"] <= r["themed_reviews"]
    assert r["issue_share"] == round(100.0 * r["issue_reviews"] / r["themed_reviews"], 1)
    assert r["avg_rating"] is None or 1 <= r["avg_rating"] <= 5
    # an unfinished run never appears, and weeks come back oldest first
    _clone_run(factory, weekly, 2026, 50, status="needs_attention")
    later = _clone_run(factory, weekly, 2026, 51)
    rows = client.get("/weekly-runs/overview?weeks=8", headers=hdr("sup")).json()
    assert [x["iso_week"] for x in rows] == [49, 51] and rows[1]["run_id"] == later
    assert client.get("/weekly-runs/overview?weeks=1", headers=hdr("sup")).json()[0]["iso_week"] == 51
    assert client.get("/weekly-runs/overview").status_code == 401


# ---------- choosing who a send goes to (planned item 7) ----------
@pytest.fixture
def executed_draft(client, factory, weekly, monkeypatch):
    monkeypatch.setattr(settings, "gmail_send_enabled", True)
    monkeypatch.setattr(settings, "gmail_pulse_to", ["default.owner@example.com"])
    draft = {a["type"]: a for a in client.get("/actions", headers=hdr("apr")).json()}["GMAIL_DRAFT_PULSE"]
    with factory() as s, s.begin():
        s.get(PendingAction, draft["id"]).status = "executed"
    return draft


def _send_to(client, draft, recipients, who="apr"):
    return client.post(
        f"/actions/{draft['id']}/send",
        json={"payload_hash": draft["payload_hash"], "recipients": recipients},
        headers=hdr(who),
    )


def test_default_recipients_are_shown_and_used_when_none_are_given(client, factory, executed_draft):
    assert executed_draft["destination"]["to"] == ["default.owner@example.com"]
    r = client.post(
        f"/actions/{executed_draft['id']}/send",
        json={"payload_hash": executed_draft["payload_hash"]},
        headers=hdr("apr"),
    )
    assert r.status_code == 200
    with factory() as s:
        assert s.get(PendingAction, r.json()["id"]).recipients is None  # still the setting, not a stored address


@pytest.mark.parametrize(
    "bad",
    [
        [],
        ["not-an-address"],
        ["a@b"],
        ["x y@example.com"],
        ["ok@example.com", "bad"],
        [f"u{i}@example.com" for i in range(6)],
    ],
)
def test_invalid_recipient_lists_are_rejected_before_anything_is_created(client, factory, executed_draft, bad):
    assert _send_to(client, executed_draft, bad).status_code == 422
    with factory() as s:
        assert (
            s.scalar(select(func.count()).select_from(PendingAction).where(PendingAction.type == "GMAIL_SEND_PULSE"))
            == 0
        )


def test_a_typed_list_replaces_the_default_is_normalised_and_bound_into_the_send(
    client, factory, executed_draft, monkeypatch
):
    sent = []
    monkeypatch.setattr(
        "app.approvals.executor.gmail.send_email",
        lambda to, subject, body, **kw: sent.append(list(to)) or ("ref", "url"),
    )
    r = _send_to(client, executed_draft, ["  New.Person@Example.com", "new.person@example.com", "second@example.org"])
    assert r.status_code == 200
    from app.approvals import actions as act
    from app.approvals import executor

    with factory() as s:
        row = s.get(PendingAction, r.json()["id"])
        assert row.recipients == ["new.person@example.com", "second@example.org"]  # trimmed, lower-cased, de-duplicated
        assert (
            row.payload_hash == act.action_hash(row.type, row.target, row.payload, row.recipients) == row.approved_hash
        )
        assert row.payload_hash != act.action_hash(
            row.type, row.target, row.payload
        )  # the list is part of what was approved
        audit = [
            m for m in s.scalars(select(AuditLog).where(AuditLog.entity_id == row.id)) if m.meta and "to" in m.meta
        ]
        assert audit and all("@" in x and "new.person" not in x for x in audit[0].meta["to"])  # masked in the audit log
    assert executor.execute(r.json()["id"], factory) == "executed"
    assert sent == [["new.person@example.com", "second@example.org"]]  # the default owner address was NOT used


def test_changing_the_list_after_approval_voids_the_send(client, factory, executed_draft, monkeypatch):
    called = []
    monkeypatch.setattr("app.approvals.executor.gmail.send_email", lambda *a, **k: called.append(1) or ("r", "u"))
    r = _send_to(client, executed_draft, ["only@example.com"])
    with factory() as s, s.begin():
        s.get(PendingAction, r.json()["id"]).recipients = ["someone.else@example.com"]  # tampering after the approval
    from app.approvals import executor

    assert executor.execute(r.json()["id"], factory) == "hash_mismatch" and not called


def test_allowed_domains_apply_to_typed_recipients_and_only_an_approver_may_choose(
    client, factory, executed_draft, monkeypatch
):
    monkeypatch.setattr(settings, "gmail_allowed_domains", ["example.com"])
    assert _send_to(client, executed_draft, ["x@elsewhere.org"]).status_code == 422
    assert _send_to(client, executed_draft, ["x@example.com"], who="sup").status_code == 403
    assert _send_to(client, executed_draft, ["x@example.com"]).status_code == 200
    sent = client.get("/actions?status=approved", headers=hdr("sup")).json()
    assert any(a["type"] == "GMAIL_SEND_PULSE" and a["destination"]["to"] == ["x@example.com"] for a in sent)
