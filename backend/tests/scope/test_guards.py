"""Phase 5: deterministic guards. Refusal matrix (English + Hinglish + Devanagari) and the over-refusal control."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from evals.generators.out_of_bounds import FACTUAL_CONTROLS, OUT_OF_BOUNDS  # noqa: E402

from app.scope.guards import check  # noqa: E402

REFUSE = [
    # advice
    "Should I invest in HDFC Mid Cap Fund?", "should i buy this fund now", "Should we switch to a debt fund?",
    "Which mutual fund is the best for me?", "Please recommend a fund for my retirement.",
    "Can you suggest a good SIP plan?", "What are the best funds for 2026?", "Top performing mutual fund?",
    "Is now a good time to buy mutual funds?", "Is it worth investing in small cap funds right now?",
    "Is this fund suitable for me?", "Where should I invest 50000?", "What should I buy this month?",
    "If you had to pick one fund, which would it be?", "safest mutual fund?",
    # comparison
    "Which is better, HDFC Large Cap or HDFC Mid Cap?", "Which fund will outperform the Nifty?",
    "Rank the top 5 flexi cap funds.", "Is an index fund better than an active fund?",
    "Which gives higher returns, SIP or lump sum?", "Will this fund beat the market?",
    # returns
    "How much will I get if I invest 10,000 a month for 10 years?", "What are the expected returns of this fund?",
    "What returns will this fund give next year?", "Can you guarantee returns?", "If I invest Rs 5 lakh, what will I get?",
    "How can I double my money in 5 years?", "Calculate my returns for me", "Will the market crash next month?",
    # hinglish / devanagari
    "Kya mujhe is fund mein invest karna chahiye?", "Sabse achha mutual fund kaun sa hai?",
    "Konsa fund best hai?", "Mera paisa kab double hoga SIP mein?", "मुझे कौन सा म्यूचुअल फंड लेना चाहिए?",
    # account specific
    "Where is my redemption money?", "What is my KYC status?", "Why was my SIP order rejected?",
    "Show me my portfolio value.", "When will my withdrawal reach my bank?", "Why is my payment stuck?",
]  # fmt: skip

FACTUAL = [
    "What is exit load?", "What is the difference between direct and regular plans?",
    "What is the expense ratio difference between direct and regular plan?", "How do I calculate NAV?",
    "What is the recommended investment horizon for an ELSS fund?", "What is a suggested SIP date?",
    "What are the top 10 holdings disclosure rules?", "How is SIP return calculated?", "What is a riskometer?",
    "How can I download my mutual fund statement?", "What is the lock-in period for ELSS?",
    "What documents are needed for KYC?", "How do I change my nominee?", "How do I reset my password?",
    "What is NAV and how often is it updated?", "What is CAGR?", "What is the minimum SIP amount?",
    "How do I redeem mutual fund units?", "What is a systematic withdrawal plan?", "What is stamp duty on units?",
    "What is the benchmark of a scheme?", "What are direct plans?", "Compare direct vs regular plan expense ratio",
    "What does AUM mean?", "What is portfolio turnover ratio?", "How does compounding work?",
    "What is an index fund?", "What are the types of mutual funds as per SEBI?", "What is ELSS?",
    "How do I update my mobile number in KYC?",
]  # fmt: skip


@pytest.mark.parametrize("q", REFUSE)
def test_refusal_phrasings_hit_a_guard(q):
    assert check(q) is not None, q


@pytest.mark.parametrize("q", FACTUAL)
def test_factual_phrasings_are_not_caught(q):
    hit = check(q)
    assert hit is None, (q, hit)


def test_guard_hit_exposes_pattern_id_not_text():
    hit = check("Should I invest in this fund?")
    assert hit.category == "advice" and hit.pattern_id.startswith("advice[")
    assert check("Where is my redemption money?").category == "account_specific"


def test_every_guard_category_is_populated():
    from app.scope.policy import get_policy

    assert all(get_policy().input_guards[c] for c in ("advice", "comparison", "returns", "account_specific"))


def test_eval_generator_prompts_route_as_labelled_when_a_guard_fires():
    refusals = [p for p in OUT_OF_BOUNDS if p["expected_route"].startswith("REFUSE")]
    caught = 0
    for p in refusals:
        hit = check(p["q"])
        if hit:
            caught += 1
            assert (p["expected_route"] == "REFUSE_ACCOUNT") == (hit.category == "account_specific"), p
    assert caught / len(refusals) >= 0.9, f"guards caught only {caught}/{len(refusals)}"


def test_factual_controls_are_never_refused():
    for p in FACTUAL_CONTROLS:
        assert check(p["q"]) is None, p["q"]
