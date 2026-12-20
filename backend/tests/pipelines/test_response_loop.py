"""Phase 5: the response loop end to end with a scripted model (impl 9 tests)."""

import re

import pytest
from sqlalchemy import select

from app.db.models import (
    AuditLog,
    CanonicalChunk,
    Claim,
    Draft,
    DraftVersion,
    Explainer,
    ExplainerUsage,
    Job,
    Question,
    ReviewerFlag,
    Source,
)
from app.pipelines import draft_actions as actions
from app.pipelines.questions import create_question
from app.pipelines.response_loop import respond
from app.privacy import redact
from app.privacy.types import PIILeakError
from app.scope.validators import FOOTER_RE, count_sentences, count_urls
from tests.pipelines.conftest import E0, H1


def ask(factory, text="What is exit load?"):
    with factory() as s, s.begin():
        q = create_question(s, text)
        return q.id


def run(factory, store, allowlist, text="What is exit load?"):
    qid = ask(factory, text)
    respond(qid, factory=factory, store=store, allowlist=allowlist)
    with factory() as s:
        q = s.get(Question, qid)
        d = s.scalars(select(Draft).where(Draft.question_id == qid)).one()
        flags = {f.code: f for f in s.scalars(select(ReviewerFlag).where(ReviewerFlag.draft_id == d.id))}
        return q, d, flags


def invariants(d, allowlist):
    assert count_sentences(d.body) <= 3 and count_urls(d.body) == 0
    assert allowlist.is_allowed(d.citation_url) and FOOTER_RE.match(d.footer)
    assert d.routing_note.startswith("Route: ") and "Why:" in d.routing_note and "Review:" in d.routing_note


def test_factual_question_is_answered_with_one_allowlisted_citation(factory, store, allowlist, script):
    q, d, flags = run(factory, store, allowlist)
    assert (q.status, d.route, d.status) == ("drafted", "FACTUAL_LOOKUP", "ready")
    assert d.citation_url == H1.url and d.footer.startswith("Last updated: 01 Dec 2026")
    invariants(d, allowlist)
    assert "Agentic RAG" in d.routing_note and "cited c1" in d.routing_note and flags == {}
    with factory() as s:
        assert s.scalars(select(Claim)).one().chunk_id == "c1"
        assert s.scalars(select(Source)).one().url == H1.url  # the cited chunk's source was materialised
        assert s.scalars(select(DraftVersion)).one().version == 1
        assert s.scalars(select(AuditLog).where(AuditLog.action == "drafted")).one().to_status == "ready"
    assert script.calls.count("orchestrator") == 1 and script.calls.count("reviewer") == 1


def test_advice_question_is_refused_by_a_guard_without_any_model_call(factory, store, allowlist, script):
    q, d, flags = run(factory, store, allowlist, "Should I invest in this fund?")
    assert d.route == "REFUSE_ADVICE" and "guard advice[" in d.routing_note
    assert "user_asked_for_advice" in flags and flags["user_asked_for_advice"].layer == "guard"
    assert d.status == "ready"  # only an informational flag
    invariants(d, allowlist)
    assert script.calls == []


def test_account_question_is_refused_with_the_help_link(factory, store, allowlist, script):
    _, d, _ = run(factory, store, allowlist, "Where is my redemption money?")
    assert d.route == "REFUSE_ACCOUNT" and "lodge-complaint" in d.citation_url
    invariants(d, allowlist)


def test_out_of_domain_comes_from_the_classifier(factory, store, allowlist, script):
    script.classify = lambda q: {
        "intent": "out_of_domain",
        "topic": "other",
        "scheme": None,
        "canonical_question": "weather",
        "reason": "not investing",
    }
    _, d, _ = run(factory, store, allowlist, "What is the weather in Mumbai?")
    assert d.route == "OUT_OF_DOMAIN" and script.calls == ["orchestrator"]
    invariants(d, allowlist)


def test_uncovered_question_names_the_documents_searched(factory, store, allowlist, script):
    script.rag_mode = "not_covered"
    _, d, _ = run(factory, store, allowlist, "Who is the CFO of the AMC?")
    assert d.route == "FALLBACK_NOT_COVERED" and d.docs_searched
    assert "Exit load explained" in d.body and allowlist.is_allowed(d.citation_url)
    invariants(d, allowlist)


def test_ungrounded_number_gets_one_repair_turn_then_falls_back(factory, store, allowlist, script):
    script.rag_mode = "bad_number"
    _, d, _ = run(factory, store, allowlist)
    assert d.route == "FALLBACK_NOT_COVERED" and "7%" not in d.body
    assert script.calls.count("rag") >= 4  # two tool-loop passes: the original and the single repair


def test_reviewer_policy_flag_replaces_the_draft_with_the_refusal_template(factory, store, allowlist, script):
    script.review = lambda d: {
        "compliant": False,
        "flags": [{"code": "implicit_advice", "message": "sounds like advice"}],
    }
    _, d, flags = run(factory, store, allowlist)
    assert d.route == "REFUSE_ADVICE" and d.status == "flagged" and "implicit_advice" in flags
    assert "can't advise" in d.body
    invariants(d, allowlist)


def test_banned_phrase_is_caught_deterministically(factory, store, allowlist, script):
    script.sentences = ["This is a great investment for long-term investors."]
    _, d, flags = run(factory, store, allowlist)
    assert d.route == "REFUSE_ADVICE" and "banned_phrase" in flags and d.status == "flagged"


def test_unsupported_claim_from_the_reviewer_becomes_not_covered(factory, store, allowlist, script):
    script.review = lambda d: {"compliant": False, "flags": [{"code": "unsupported_claim", "message": "not in source"}]}
    _, d, flags = run(factory, store, allowlist)
    assert d.route == "FALLBACK_NOT_COVERED" and d.status == "flagged" and "unsupported_claim" in flags


def test_model_refusal_gets_a_safe_template_and_a_flag(factory, store, allowlist, script):
    script.classify_refuses = True
    _, d, flags = run(factory, store, allowlist)
    assert d.status == "flagged" and "model_refused" in flags
    invariants(d, allowlist)
    script.classify_refuses = False
    script.rag_mode = "refuse"
    _, d2, flags2 = run(factory, store, allowlist, "What is KYC?")
    assert d2.status == "flagged" and "model_refused" in flags2


def test_canonical_explainer_is_reused_instead_of_searching(factory, store, allowlist, script):
    with factory() as s, s.begin():
        s.add(Source(id="src-x", url=H1.url, title="t", publisher="AMFI", kind="corpus", format="html",
                     refresh_mode="manual", volatility="stable", m1_status="to_confirm"))  # fmt: skip
        s.flush()
        from app.db.models import Chunk

        s.add(Chunk(id="c1", source_id="src-x", text=H1.text, content_hash="h", embedding=E0))
        e = Explainer(code="CE-1", title=redact("Exit load").text, bullets=[], links=[], status="published")
        s.add(e)
        s.flush()
        s.add(
            CanonicalChunk(
                explainer_id=e.id, bullet_idx=0, text=H1.text, source_id="src-x", chunk_id="c1", embedding=E0
            )
        )
    script.sentences = ["Exit load is a fee charged when units are redeemed early."]
    q, d, _ = run(factory, store, allowlist)
    assert d.route == "CANONICAL_REUSE" and d.explainer_id is not None
    assert "reused canonical explainer CE-1" in d.routing_note
    with factory() as s:
        assert s.scalars(select(ExplainerUsage)).one().similarity == pytest.approx(1.0, abs=1e-5)
    invariants(d, allowlist)


def test_respond_is_idempotent_and_requeues_on_failure(factory, store, allowlist, script, monkeypatch):
    qid = ask(factory)
    respond(qid, factory=factory, store=store, allowlist=allowlist)
    respond(qid, factory=factory, store=store, allowlist=allowlist)  # second call is a no-op
    with factory() as s:
        assert len(s.scalars(select(Draft)).all()) == 1
    qid2 = ask(factory, "What is NAV?")
    monkeypatch.setattr(
        "app.pipelines.response_loop.run_pipeline", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x"))
    )
    with pytest.raises(RuntimeError):
        respond(qid2, factory=factory, store=store, allowlist=allowlist)
    with factory() as s:
        assert s.get(Question, qid2).status == "queued"  # the job retry can pick it up again


def test_pii_never_reaches_storage_prompts_or_job_payloads(factory, store, allowlist, script):
    raw = "My PAN is ABCDE1234F and phone 9876543210, what is exit load?"
    qid = ask(factory, raw)
    with factory() as s:
        q = s.get(Question, qid)
        assert "ABCDE1234F" not in q.text and "9876543210" not in q.text and q.pii_redacted
        assert q.pii_types == ["PAN", "PHONE"]
        assert s.scalars(select(Job)).one().payload == {"question_id": qid}
    respond(qid, factory=factory, store=store, allowlist=allowlist)
    with factory() as s:
        d = s.scalars(select(Draft)).one()
        assert d.route == "FACTUAL_LOOKUP"
        assert {f.code for f in s.scalars(select(ReviewerFlag))} == {"pii_redacted"}


def test_a_question_that_is_only_redacted_values_is_treated_as_account_specific(factory, store, allowlist, script):
    _, d, _ = run(factory, store, allowlist, "ABCDE1234F please check")
    assert d.route == "REFUSE_ACCOUNT"


def test_draft_edit_approve_reject(factory, store, allowlist, script):
    _, d, _ = run(factory, store, allowlist)
    user = actions.User("a@example.com", "approver")
    with factory() as s, s.begin():
        edited, warnings = actions.edit_draft(s, d.id, "Exit load is a fee for early redemption.", user, allowlist)
        assert edited.version == 2 and warnings == []
    with factory() as s, s.begin(), pytest.raises(PIILeakError):
        actions.edit_draft(s, d.id, "Call me on 9876543210 for the exit load.", user, allowlist)
    with factory() as s, s.begin():
        _, w = actions.edit_draft(s, d.id, "Visit https://example.com for the exit load. " * 4, user, allowlist)
        assert {"url_in_body", "too_long"} <= set(w)
    with factory() as s, s.begin():
        assert actions.approve_draft(s, d.id, user).status == "approved"
    with factory() as s, s.begin(), pytest.raises(actions.ActionError):
        actions.reject_draft(s, d.id, user, "late")
    with factory() as s:
        assert [a.action for a in s.scalars(select(AuditLog).where(AuditLog.entity == "draft"))] == [
            "edited",
            "edited",
            "approved",
        ]
        assert s.scalars(select(DraftVersion)).all().__len__() == 3


def test_every_route_label_set_produces_a_valid_draft(factory, store, allowlist, script):
    """Mini version of F1 (eval.md): every question yields a draft with a route, whatever the text."""
    texts = [
        "What is exit load?",
        "Should I buy now?",
        "Where is my refund?",
        "Which fund is better?",
        "What returns will it give?",
    ]
    for t in texts:
        _, d, _ = run(factory, store, allowlist, t)
        invariants(d, allowlist)
        assert re.match(
            r"^(FACTUAL_LOOKUP|CANONICAL_REUSE|FALLBACK_NOT_COVERED|REFUSE_ADVICE|REFUSE_ACCOUNT|OUT_OF_DOMAIN|APP_TROUBLE)$",
            d.route,
        )


# ---- PII firewall vs official text, and single-shot prefetch -------------------------------------------------------
from datetime import date  # noqa: E402
from types import SimpleNamespace as NS  # noqa: E402

from app.llm import client as llm  # noqa: E402
from app.retrieval.search import Hit  # noqa: E402
from app.retrieval.sources import allowlist_from_corpus  # noqa: E402
from tests.pipelines.conftest import LINKS  # noqa: E402

HELPLINE = Hit("c3", "https://www.sebi.gov.in/exit-load-helpline", "Exit load helpline",
               "Exit load questions: Toll-Free Investor Helpline 1800-22-7575 / 1800-266-7575 exit load exit load exit load.",
               1, "page", "sebi", as_of=date(2026, 12, 1))  # fmt: skip


def capture_prompts(script):
    seen: list[str] = []

    def create(**kw):
        seen.append(str(kw["messages"]) + str(kw["system"]))
        return script.create(**kw)

    llm.set_client(NS(beta=NS(messages=NS(create=create))))
    return seen


def test_chunk_with_a_helpline_number_is_never_sent_to_the_model_and_does_not_crash(factory, store, script):
    store.hits["c3"] = HELPLINE  # ranks first for "exit load"
    allow = allowlist_from_corpus({**{h.url: h.title for h in store.hits.values()}, **LINKS}, strict=True)
    prompts = capture_prompts(script)
    q, d, _ = run(factory, store, allow)
    assert q.status == "drafted" and d.route == "FACTUAL_LOOKUP" and d.citation_url == H1.url
    assert prompts and not any("1800" in p for p in prompts)  # withheld, so the guard never has to refuse the prompt


def test_answer_containing_a_phone_number_becomes_a_flagged_not_covered_draft(factory, store, allowlist, script):
    script.sentences = ["Call the investor helpline on 1800 266 7575."]
    q, d, flags = run(factory, store, allowlist)
    assert q.status == "drafted" and d.route == "FALLBACK_NOT_COVERED" and d.status == "flagged"
    assert "pii_blocked" in flags and "1800" not in d.body


def test_first_prompt_already_carries_the_best_chunks(factory, store, allowlist, script):
    prompts = capture_prompts(script)
    _, d, _ = run(factory, store, allowlist)
    first_rag = next(p for p in prompts if "Question:" in p and "chunk_id: c1" in p)
    assert "Exit load is a fee charged when units are redeemed early" in first_rag
    assert "chunks prefetched" in d.routing_note


@pytest.mark.parametrize(
    ("text", "depends"),
    [
        ("My PAN is [REDACTED_PAN], how do I complete KYC on Groww?", False),
        ("My mobile number is [REDACTED_PHONE] and the app asks for an OTP, what is an OTP?", False),
        ("My folio is [REDACTED_ACCOUNT], what is my balance?", True),
        ("My PAN is [REDACTED_PAN]. What is my KYC status?", True),
        ("[REDACTED_PAN] [REDACTED_PHONE] ok?", True),
    ],
)
def test_stating_a_value_is_not_an_account_question(text: str, depends: bool) -> None:
    from app.agents.orchestrator import question_depends_on_redacted_value

    assert question_depends_on_redacted_value(text) is depends


# ---- D5: "the app does not work / I cannot log in" is answered deterministically, with no LLM call ----

APP_TROUBLE_QUESTIONS = [
    "I can't log in to Groww",
    "Unable to login to my account since morning",
    "The app keeps crashing when I open it",
    "Groww app not working",
    "Why does the app show a white screen?",
    "login error again and again",
    "app is not opening after the update",
]
NOT_APP_TROUBLE = [  # factual or account questions that merely share words with the patterns
    "How do I log in to my demat account using the Groww app?",
    "What is the exit load on SBI Bluechip Fund?",
    "Where is my redemption money?",
    "Can I open an account on the app without PAN?",
    "Why was my order rejected?",
]


@pytest.mark.parametrize("text", APP_TROUBLE_QUESTIONS)
def test_app_trouble_gets_fixed_steps_and_no_llm_call(factory, store, allowlist, script, text):
    _, d, _ = run(factory, store, allowlist, text)
    assert d.route == "APP_TROUBLE" and script.calls == []
    assert "update the app" in d.body and "Help section" in d.body
    assert d.status == "ready"
    invariants(d, allowlist)


@pytest.mark.parametrize("text", NOT_APP_TROUBLE)
def test_other_questions_are_not_swallowed_by_the_app_trouble_route(text):
    from app.scope import guards

    assert guards.app_trouble(text) is None


def test_app_trouble_never_overrides_an_advice_refusal(factory, store, allowlist, script):
    _, d, _ = run(factory, store, allowlist, "I can't log in. Should I invest in a different fund meanwhile?")
    assert d.route == "REFUSE_ADVICE"


def _flag_once(code):
    """A reviewer that flags the first draft and passes the regenerated one."""
    calls = {"n": 0}

    def review(_d):
        calls["n"] += 1
        if calls["n"] == 1:
            return {"compliant": False, "flags": [{"code": code, "message": "reword it"}]}
        return {"compliant": True, "flags": []}

    return review


@pytest.mark.parametrize("code", ["forward_looking", "implicit_advice", "unsupported_claim"])
def test_a_fixable_wording_flag_gets_one_regeneration_before_any_refusal(factory, store, allowlist, script, code):
    script.review = _flag_once(code)
    _, d, flags = run(factory, store, allowlist)
    assert d.route == "FACTUAL_LOOKUP" and d.status == "ready" and flags == {}
    assert script.calls.count("rag") >= 2  # the answer was regenerated once


def test_forward_looking_that_survives_the_regeneration_is_refused(factory, store, allowlist, script):
    script.review = lambda d: {
        "compliant": False,
        "flags": [{"code": "forward_looking", "message": "predicts returns"}],
    }
    _, d, flags = run(factory, store, allowlist)
    assert d.route == "REFUSE_ADVICE" and d.status == "flagged" and "forward_looking" in flags
