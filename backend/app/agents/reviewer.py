"""Reviewer agent (impl 9.5): deterministic validators for every route, then an LLM compliance review for answers.

Templates are pre-approved text, so only the deterministic layer (and PII check) runs on them.
Flags carry codes and short messages, never the matched text.
"""

from dataclasses import dataclass, field
from typing import Literal

from sqlalchemy.orm import Session

from app.llm import client as llm
from app.llm.client import StrictModel
from app.privacy.types import PIILeakError, assert_clean
from app.retrieval.sources import Allowlist
from app.scope.templates import RenderedDraft
from app.scope.validators import count_sentences, count_urls, footer_ok, numbers_grounded, output_banned

from .prompts import load

ANSWER_ROUTES = ("FACTUAL_LOOKUP", "CANONICAL_REUSE")
POLICY_CODES = {
    "implicit_advice", "suitability", "comparative", "forward_looking", "banned_phrase", "pii_in_draft", "source_not_allowed",
}  # fmt: skip
FIXABLE_CODES = {"too_long", "unsupported_number", "url_in_body"}
INFO_CODES = {"user_asked_for_advice", "pii_redacted"}


@dataclass(frozen=True)
class Flag:
    code: str
    layer: Literal["validator", "llm", "guard", "privacy"]
    message: str = ""


class ReviewFlag(StrictModel):
    code: Literal[
        "implicit_advice", "suitability", "comparative", "forward_looking", "unsupported_claim", "tone", "other"
    ]
    message: str


class Review(StrictModel):
    compliant: bool
    flags: list[ReviewFlag]


@dataclass
class ReviewOutcome:
    flags: list[Flag] = field(default_factory=list)

    @property
    def codes(self) -> set[str]:
        return {f.code for f in self.flags}

    @property
    def action(self) -> Literal["ready", "regenerate", "refuse_advice", "not_covered", "model_refused"]:
        c = self.codes
        if "model_refused" in c:
            return "model_refused"
        if c & POLICY_CODES:
            return "refuse_advice"
        if "unsupported_claim" in c:
            return "not_covered"
        if c & FIXABLE_CODES:
            return "regenerate"
        return "ready"


def deterministic_flags(draft: RenderedDraft, route: str, chunk_texts: list[str], allowlist: Allowlist) -> list[Flag]:
    flags: list[Flag] = []
    if count_sentences(draft.body) > 3:
        flags.append(Flag("too_long", "validator", "More than 3 sentences"))
    if count_urls(draft.body) != 0:
        flags.append(Flag("url_in_body", "validator", "URL in body"))
    if not allowlist.is_allowed(draft.citation_url):
        flags.append(Flag("source_not_allowed", "validator", "Citation is not on the allowlist"))
    if output_banned(draft.body):
        flags.append(Flag("banned_phrase", "validator", "Banned phrase in body"))
    if not footer_ok(draft.footer):
        flags.append(Flag("footer_invalid", "validator", "Footer format"))
    if route in ANSWER_ROUTES and numbers_grounded([draft.body], chunk_texts):
        flags.append(Flag("unsupported_number", "validator", "A number is not in the cited source"))
    try:
        assert_clean(draft.body, what="draft")
    except PIILeakError:
        flags.append(Flag("pii_in_draft", "privacy", "PII detected in draft"))
    return flags


def review(
    *, question_id: int, question_text: str, draft: RenderedDraft, route: str, chunk_texts: list[str],
    allowlist: Allowlist, pii_redacted: bool, session: Session | None = None,
) -> ReviewOutcome:  # fmt: skip
    out = ReviewOutcome(deterministic_flags(draft, route, chunk_texts, allowlist))
    if route in ANSWER_ROUTES:  # layer 2: LLM review (answers only; templates are pre-approved)
        sources = "\n---\n".join(chunk_texts)[:12000]
        user = f"Question: {question_text}\n\nDraft:\n{draft.body}\n\nSource chunks:\n{sources}"
        r = llm.structured(
            agent="reviewer", subject=("question", question_id), system=load("reviewer_system"), user=user,
            schema=Review, effort="high", session=session, max_tokens=4000,
        )  # fmt: skip
        out.flags += [Flag(f.code, "llm", f.message[:200]) for f in r.flags]
        if not r.compliant and not r.flags:
            out.flags.append(Flag("other", "llm", "Reviewer marked the draft non-compliant"))
    if route == "REFUSE_ADVICE":
        out.flags.append(Flag("user_asked_for_advice", "guard", "Flagged: User asked for advice"))
    if pii_redacted:
        out.flags.append(Flag("pii_redacted", "privacy", "PII removed from question"))
    return out
