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
POLICY_CODES = {"suitability", "comparative", "pii_in_draft", "source_not_allowed"}
# Wording problems the drafter can usually fix: one regeneration with the reviewer's message, and only then a refusal
# (forward_looking, implicit_advice) or a not-covered reply (unsupported_claim). The regenerated draft goes through the
# whole review again, so nothing ships that the reviewer still flags. Found live: "how does expense ratio affect
# returns" was refused outright because one sentence said a high ratio "drags on returns". Suitability, comparison and
# PII and source checks are never retried: they refuse at once. A banned phrase gets the same single rewrite.
FIXABLE_CODES = {
    "too_long",
    "unsupported_number",
    "url_in_body",
    "banned_phrase",
    "forward_looking",
    "implicit_advice",
    "unsupported_claim",
}
REFUSE_IF_STILL_FLAGGED = {"banned_phrase", "forward_looking", "implicit_advice"}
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
        if c & FIXABLE_CODES:
            return "regenerate"
        return "ready"

    @property
    def final_action(self) -> Literal["ready", "refuse_advice", "not_covered", "model_refused"]:
        """The action once the one regeneration has been spent: whatever is still fixable is no longer fixed."""
        a = self.action
        if a != "regenerate":
            return a
        return "refuse_advice" if self.codes & REFUSE_IF_STILL_FLAGGED else "not_covered"


def deterministic_flags(draft: RenderedDraft, route: str, chunk_texts: list[str], allowlist: Allowlist) -> list[Flag]:
    flags: list[Flag] = []
    if count_sentences(draft.body) > 3:
        flags.append(Flag("too_long", "validator", "More than 3 sentences"))
    if count_urls(draft.body) != 0:
        flags.append(Flag("url_in_body", "validator", "URL in body"))
    if not allowlist.is_allowed(draft.citation_url):
        flags.append(Flag("source_not_allowed", "validator", "Citation is not on the allowlist"))
    if output_banned(draft.body):
        flags.append(
            Flag(
                "banned_phrase",
                "validator",
                "Contains evaluative or return-implying wording: state only the neutral facts",
            )
        )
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
