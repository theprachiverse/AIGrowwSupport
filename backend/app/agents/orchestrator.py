"""Orchestrator: deterministic guards first, then an LLM classifier. A guard hit can never be overridden (impl 9.2)."""

import re
from dataclasses import dataclass
from typing import Literal

from sqlalchemy.orm import Session

from app.llm import client as llm
from app.llm.client import StrictModel
from app.scope import guards

Route = Literal["FACTUAL", "REFUSE_ADVICE", "REFUSE_ACCOUNT", "OUT_OF_DOMAIN", "APP_TROUBLE"]
_ACCOUNT_NOUN = re.compile(r"\b(account|folio|order|sip|redemption|withdrawal|payment|portfolio|balance|kyc)\b", re.I)
_REDACTED = re.compile(r"\[REDACTED_[A-Z]+\]")
_WORD = re.compile(r"[A-Za-z]{3,}")
# "my PAN is [REDACTED_PAN]", "my mobile number: [REDACTED_PHONE]": the user states a value as context; that is not a
# request about their own account.
_STATES_VALUE = re.compile(r"\bmy\b[^.?!\[\]:]{0,40}?(?:\b(?:is|are|was)\b|:)\s*\[REDACTED_[A-Z]+\]", re.I)


class Classification(StrictModel):
    intent: Literal["factual", "advice", "comparison", "returns", "account_specific", "out_of_domain"]
    topic: str  # short slug, e.g. exit_load, kyc, sip, nav, app_login, other
    scheme: str | None
    canonical_question: str  # short normalised form of the question
    reason: str  # one short sentence, used in the routing note


@dataclass(frozen=True)
class RouteDecision:
    route: Route
    cls: Classification | None
    why: str
    guard: str | None = None


_INTENT_ROUTE: dict[str, Route] = {
    "factual": "FACTUAL", "advice": "REFUSE_ADVICE", "comparison": "REFUSE_ADVICE", "returns": "REFUSE_ADVICE",
    "account_specific": "REFUSE_ACCOUNT", "out_of_domain": "OUT_OF_DOMAIN",
}  # fmt: skip


def question_depends_on_redacted_value(text: str) -> bool:
    """True when what remains after removing [REDACTED_*] tokens is too thin to answer, or names an account item."""
    rest = _REDACTED.sub(" ", _STATES_VALUE.sub(" ", text))
    return len(_WORD.findall(rest)) < 4 or bool(re.search(r"\bmy\b", rest, re.I) and _ACCOUNT_NOUN.search(rest))


def _system() -> str:
    from .prompts import load

    return load("orchestrator_system")


def decide(text: str, *, question_id: int, pii_redacted: bool = False, session: Session | None = None) -> RouteDecision:
    hit = guards.check(text)
    if hit is None or hit.category == "account_specific":
        trouble = guards.app_trouble(text)
        if trouble:  # D5: "can't log in / app not working" is help, not an account lookup; no LLM call
            return RouteDecision("APP_TROUBLE", None, f"deterministic app-trouble pattern {trouble}", trouble)
    if hit:
        route: Route = "REFUSE_ACCOUNT" if hit.category == "account_specific" else "REFUSE_ADVICE"
        return RouteDecision(route, None, f"deterministic guard {hit.pattern_id}", hit.pattern_id)
    cls = llm.structured(
        agent="orchestrator", subject=("question", question_id), system=_system(), user=text,
        schema=Classification, effort="low", session=session, max_tokens=2000,
    )  # fmt: skip
    route = _INTENT_ROUTE[cls.intent]
    if pii_redacted and route == "FACTUAL" and question_depends_on_redacted_value(text):
        route = "REFUSE_ACCOUNT"
    return RouteDecision(route, cls, cls.reason)
