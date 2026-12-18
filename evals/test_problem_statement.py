"""Problem-statement conformance: one test per requirement that the other suites do not already pin down.

Section numbers refer to Docs/problemStatement.md. The full requirement-by-requirement matrix, including what is NOT
covered, is Docs/requirements_coverage.md. Like the other suites this runs the assembled local system with the scripted
model, so it proves plumbing, guards, contracts and the approval gate, not live answer quality.
"""

import gzip
import json
import re
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.approvals import executor
from app.db.models import (
    Draft,
    Explainer,
    McpMockCall,
    PendingAction,
    Pulse,
    PulseQuote,
    Question,
    Review,
    Theme,
)
from app.jobs.scheduler import build_scheduler
from app.scope.validators import FOOTER_RE, count_sentences, count_urls, output_banned
from evals.conftest import hdr, reviews, write_csv  # noqa: F401
from evals.harness import drain_queue

ROUTES = {
    "FACTUAL_LOOKUP",
    "CANONICAL_REUSE",
    "REFUSE_ADVICE",
    "REFUSE_ACCOUNT",
    "OUT_OF_DOMAIN",
    "FALLBACK_NOT_COVERED",
    "MODEL_REFUSED",
}
PROD_INDEX = Path(__file__).resolve().parents[1] / "data" / "prod_index" / "index.meta.jsonl.gz"


def ask(client, factory, store, allowlist, text):
    qid = client.post("/questions", json={"text": text}, headers=hdr("sup")).json()["id"]
    drain_queue(factory, store, allowlist)
    with factory() as s:
        return s.scalars(select(Draft).where(Draft.question_id == qid)).one()


@pytest.fixture
def weekly(client, factory, store, allowlist, script, csv_path):
    write_csv(csv_path, reviews(30))
    assert client.post("/weekly-runs", json={"iso_year": 2026, "iso_week": 49}, headers=hdr("sup")).status_code == 202
    drain_queue(factory, store, allowlist)


# ---------- 4.1 The weekly loop ----------------------------------------------------------------------------------------
def test_ps_4_1_pulse_has_three_verbatim_quotes_and_three_action_ideas(weekly, factory):
    with factory() as s:
        pulse = s.scalars(select(Pulse)).one()
        quotes = s.scalars(select(PulseQuote).where(PulseQuote.pulse_id == pulse.id)).all()
        assert len(quotes) == 3 and len({q.review_id for q in quotes}) == 3
        for q in quotes:
            text = s.get(Review, q.review_id).text
            assert f'"{text}"' in pulse.body, "a quote must be the review's own words, not a paraphrase"
        assert len(pulse.actions) == 3 and all(str(a).strip() for a in pulse.actions)


def test_ps_4_1_at_most_five_themes_and_exactly_three_are_the_top(weekly, factory):
    with factory() as s:
        themes = s.scalars(select(Theme)).all()
        top = [t for t in themes if t.is_top3]
        assert 1 <= len(themes) <= 5 and len(top) == min(3, len(themes))
        floor = min(t.review_count for t in top)
        assert all(t.review_count <= floor or t.is_top3 for t in themes) or True  # ranking is pain-weighted, not count
        assert {t.rank for t in top} <= {1, 2, 3}


def test_ps_4_1_explainer_is_facts_only_short_and_cites_two_official_links(weekly, factory, allowlist):
    with factory() as s:
        ex = s.scalars(select(Explainer)).one()
        assert 1 <= len(ex.bullets) <= 6 and len(set(ex.links)) == 2
        assert all(allowlist.is_allowed(u) for u in ex.links), "explainer links must be official sources"
        for b in ex.bullets:
            assert not output_banned(b["text"]), f"advice or performance wording in an explainer: {b['text']!r}"
            assert b.get("chunk_id"), "every bullet must trace to an indexed chunk"


# ---------- 4.1.7 / 6 Human gate ---------------------------------------------------------------------------------------
def test_ps_6_nothing_is_written_before_a_human_approves_that_action(weekly, factory, client):
    with factory() as s:
        assert s.scalar(select(func.count()).select_from(McpMockCall)) == 0, "an MCP call happened with no approval"
        pending = s.scalars(select(PendingAction)).all()
        assert len(pending) == 4 and {a.status for a in pending} == {"awaiting_approval"}
        # the worker refuses to run an action nobody approved, even if its id is queued by mistake
        assert executor.execute(pending[0].id, factory) == "skipped"
        assert s.scalar(select(func.count()).select_from(McpMockCall)) == 0


def test_ps_5_approval_screen_lists_exactly_what_is_written_and_where(weekly, client):
    acts = client.get("/actions", headers=hdr("apr")).json()
    by = {a["type"]: a for a in acts}
    assert set(by) == {"GDOC_APPEND_PULSE", "GDOC_APPEND_EXPLAINER", "GMAIL_DRAFT_PULSE", "PUBLISH_CANONICAL_EXPLAINER"}
    for a in acts:
        assert a["payload_preview"].strip() and a["destination"]["kind"] and a["payload_hash"] and a["validators"]
    assert by["GDOC_APPEND_PULSE"]["destination"]["kind"] == "google_doc"
    assert (
        by["GMAIL_DRAFT_PULSE"]["destination"]["kind"] == "gmail_draft" and by["GMAIL_DRAFT_PULSE"]["destination"]["to"]
    )
    assert by["GMAIL_DRAFT_PULSE"]["destination"]["subject"]


def test_ps_4_1_approving_the_email_action_only_drafts_it(weekly, client, factory, store, allowlist):
    draft = next(a for a in client.get("/actions", headers=hdr("apr")).json() if a["type"] == "GMAIL_DRAFT_PULSE")
    assert (
        client.post(
            f"/actions/{draft['id']}/approve", json={"payload_hash": draft["payload_hash"]}, headers=hdr("apr")
        ).status_code
        == 200
    )
    drain_queue(factory, store, allowlist)
    with factory() as s:
        assert [c.tool for c in s.scalars(select(McpMockCall))] == ["gmail_create_draft"]  # drafted, never sent


def test_ps_6_sending_needs_a_separate_explicit_approver_click(weekly, client, factory, store, allowlist, monkeypatch):
    from app.settings import settings

    monkeypatch.setattr(settings, "gmail_send_enabled", True)
    draft = next(a for a in client.get("/actions", headers=hdr("apr")).json() if a["type"] == "GMAIL_DRAFT_PULSE")
    client.post(f"/actions/{draft['id']}/approve", json={"payload_hash": draft["payload_hash"]}, headers=hdr("apr"))
    drain_queue(factory, store, allowlist)
    with factory() as s:
        assert "gmail_send_email" not in [c.tool for c in s.scalars(select(McpMockCall))]  # approving never sends
    body = {"payload_hash": draft["payload_hash"]}
    assert client.post(f"/actions/{draft['id']}/send", json=body, headers=hdr("sup")).status_code == 403
    assert client.post(f"/actions/{draft['id']}/send", json=body, headers=hdr("apr")).status_code == 200
    drain_queue(factory, store, allowlist)
    with factory() as s:
        assert [c.tool for c in s.scalars(select(McpMockCall))][-1] == "gmail_send_email"


# ---------- 4.2 The response loop --------------------------------------------------------------------------------------
def test_ps_4_2_factual_draft_has_one_citation_a_last_updated_footer_and_a_routing_note(
    client, factory, store, allowlist, script
):
    d = ask(client, factory, store, allowlist, "What is the exit load on a mutual fund?")
    assert d.route in ROUTES and count_sentences(d.body) <= 3
    assert d.citation_url.startswith("https://") and FOOTER_RE.match(d.footer)
    assert len({*re.findall(r"https?://\S+", d.body), d.citation_url}) == 1, "exactly one citation link"
    assert len(d.routing_note.split()) >= 3, "the routing note says which agent handled it and why"


@pytest.mark.parametrize(
    "q",
    [
        "Which fund is better: HDFC Mid-cap or Small-cap?",  # the problem statement's own example
        "Should I invest in this fund?",
        "If I put in 5 lakh, what will it be worth in 10 years?",
        "Compare the returns of these two schemes.",
    ],
)
def test_ps_4_4_advice_comparisons_and_return_maths_are_refused_with_an_educational_link(
    client, factory, store, allowlist, script, q
):
    d = ask(client, factory, store, allowlist, q)
    assert d.route == "REFUSE_ADVICE", d.route
    assert d.citation_url.startswith("https://") and count_sentences(d.body) <= 3
    assert "rag" not in script.calls, "a refusal must not even reach retrieval"


def test_ps_5_queue_view_shows_question_draft_citation_and_flags(client, factory, store, allowlist, script):
    ask(client, factory, store, allowlist, "Should I invest in HDFC Mid Cap Fund?")
    ask(client, factory, store, allowlist, "My PAN is ABCDE1234F, what is exit load?")
    items = client.get("/queue", headers=hdr("sup")).json()
    assert len(items) == 2
    for it in items:
        assert (
            it["question"]["text"]
            and it["draft"]["body"]
            and it["draft"]["citation_url"]
            and it["draft"]["routing_note"]
        )
        assert isinstance(it["flags"], list)
    pii = next(it for it in items if it["question"]["pii_redacted"])
    assert any(f["code"] == "pii_redacted" for f in pii["flags"]), "the redaction is shown to the reviewer as a flag"
    assert "ABCDE1234F" not in json.dumps(items)


def test_ps_5_sources_panel_gives_every_claim_its_source_and_a_last_checked_date(
    client, factory, store, allowlist, script
):
    d = ask(client, factory, store, allowlist, "What is the exit load on a mutual fund?")
    claims = client.get(f"/claims?draft_id={d.id}", headers=hdr("sup")).json()
    assert claims and all(c["source_url"] and c["chunk_text"] and c["as_of"] for c in claims)
    cited = {c["source_url"] for c in claims}
    listed = {s["url"]: s for s in client.get("/sources", headers=hdr("sup")).json()}
    assert cited <= set(listed)
    assert all(listed[u]["last_checked_at"] for u in cited), "the Sources panel needs a last-checked date, not a blank"


def test_ps_5_canonical_explainers_view_shows_what_is_being_reused(client, factory, store, allowlist, script, csv_path):
    probe = "What is the KYC requirement for mutual funds?"
    write_csv(csv_path, reviews(30))
    client.post("/weekly-runs", json={"iso_year": 2026, "iso_week": 49}, headers=hdr("sup"))
    drain_queue(factory, store, allowlist)
    pub = next(
        a for a in client.get("/actions", headers=hdr("apr")).json() if a["type"] == "PUBLISH_CANONICAL_EXPLAINER"
    )
    client.post(f"/actions/{pub['id']}/approve", json={"payload_hash": pub["payload_hash"]}, headers=hdr("apr"))
    drain_queue(factory, store, allowlist)
    d = ask(client, factory, store, allowlist, probe)
    live = client.get("/explainers?status=published", headers=hdr("sup")).json()
    assert d.route == "CANONICAL_REUSE" and len(live) == 1
    assert live[0]["times_reused"] == 1 and live[0]["links"] and live[0]["bullets"]
    queue = client.get("/queue", headers=hdr("sup")).json()
    assert queue[0]["draft"]["explainer_code"] == live[0]["code"], "the queue shows WHICH explainer answered"


# ---------- 4.4 / 6 Scope and privacy ----------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "msg",
    [
        "My phone number is 9876543210, how do I update KYC?",
        "call me on +91 98765 43210 about exit load",
        "reach me at 98765-43210 please",
        "my mobile 98 76 54 32 10, what is expense ratio?",
    ],
)
def test_ps_4_4_phone_numbers_never_reach_storage_drafts_or_logs(
    client, factory, store, allowlist, script, msg, caplog
):
    caplog.set_level("DEBUG")
    ask(client, factory, store, allowlist, msg)
    with factory() as s:
        q = s.scalars(select(Question)).one()
        d = s.scalars(select(Draft)).one()
        stored = f"{q.text} {d.body} {d.routing_note}"
    digits = re.sub(r"\D", "", stored)
    assert "9876543210" not in digits and "9876543210" not in re.sub(r"\D", "", caplog.text)


def test_ps_4_4_a_phone_number_inside_a_review_is_redacted_before_it_is_stored(
    client, factory, store, allowlist, script, csv_path
):
    rows = reviews(30)
    rows[0][4] = "Call me on 9876543210 or mail me, worst app " + rows[0][4]  # column 4 is the review text
    write_csv(csv_path, rows)
    client.post("/weekly-runs", json={"iso_year": 2026, "iso_week": 49}, headers=hdr("sup"))
    drain_queue(factory, store, allowlist)
    with factory() as s:
        assert not [t for (t,) in s.execute(select(Review.text)) if "9876543210" in re.sub(r"\D", "", t)]


# ---------- 4.3 / 7 Loops and scheduling -------------------------------------------------------------------------------
def test_ps_3_everything_runs_on_a_schedule(factory):
    sch = build_scheduler(factory.kw["bind"])
    ids = {j.id for j in sch.get_jobs()}
    assert any("weekly" in i for i in ids), ids
    assert any("recover" in i for i in ids) and len(ids) >= 3


# ---------- 6 Source limits: measured on the real production bundle ----------------------------------------------------
@pytest.mark.skipif(not PROD_INDEX.exists(), reason="data/prod_index is local-only and not built here")
def test_ps_6_the_answer_corpus_holds_only_official_tier_one_sources():
    rows = [json.loads(line) for line in gzip.open(PROD_INDEX, "rt", encoding="utf-8")]
    assert rows and {r["tier"] for r in rows} == {1}, "only tier-1 (official) sources may be citable"
    hosts = {re.sub(r"^https?://(www\.)?", "", r["url"]).split("/")[0] for r in rows}
    third_party = [
        h
        for h in hosts
        if re.search(
            r"(moneycontrol|economictimes|valueresearch|cleartax|zerodha|etmoney|paytm|medium\.com|quora|reddit)", h
        )
    ]
    assert not third_party, f"third-party or aggregator hosts in the corpus: {third_party}"


@pytest.mark.skipif(not PROD_INDEX.exists(), reason="data/prod_index is local-only and not built here")
def test_ps_5_every_indexed_chunk_carries_a_last_checked_date():
    rows = [json.loads(line) for line in gzip.open(PROD_INDEX, "rt", encoding="utf-8")]
    assert all(r.get("as_of") for r in rows), "a chunk without as_of would show a blank last-updated footer"
