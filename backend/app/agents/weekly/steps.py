"""The four weekly LLM steps (impl 10.4). Inputs are redacted review text (the LLM wrapper re-scans them)."""

import re
from typing import Literal

from pydantic import Field
from sqlalchemy.orm import Session

from app.agents.prompts import load
from app.llm import client as llm
from app.llm.client import StrictModel
from app.scope.validators import output_banned

Category = Literal[
    "onboarding",
    "kyc",
    "payments",
    "statements",
    "withdrawals",
    "app_performance",
    "customer_support",
    "fees_charges",
    "other",
]


class ThemeLabel(StrictModel):
    label: Category
    display_name: str
    description: str


class ConfusionOut(StrictModel):
    statement: str
    theme_id: int
    evidence_review_ids: list[int]


class PulseParts(StrictModel):
    theme_lines: list[str]
    confusion_line: str
    quote_review_ids: list[int]
    actions: list[str]


class ExplainerBullet(StrictModel):
    text: str
    chunk_id: str


class ExplainerDraft(StrictModel):
    title: str
    bullets: list[ExplainerBullet] = Field(default_factory=list)


class RelevanceVerdict(StrictModel):
    directly_answers: bool
    reason: str
    # 1-based numbers of bullets that are not about the confusion (or about a different product); they are dropped.
    off_topic_bullets: list[int] = Field(default_factory=list)


class StepFailed(Exception):
    """A generator output that failed its code-side checks after the allowed retries."""


def _reviews_block(rows: list[tuple[int, str]]) -> str:
    return "\n".join(f"[{rid}] {text}" for rid, text in rows)


def label_theme(
    *, run_id: int, theme_no: int, rows: list[tuple[int, str]], terms: list[str], session: Session
) -> ThemeLabel:
    user = f"Keywords: {', '.join(terms) or 'none'}\nReviews closest to the centre:\n{_reviews_block(rows)}"
    return llm.structured(
        agent="theme_labeler", subject=("weekly_run", run_id * 100 + theme_no), system=load("weekly_label_system"),
        user=user, schema=ThemeLabel, effort="low", session=session, max_tokens=1500,
    )  # fmt: skip


def find_confusion(
    *, run_id: int, themes: dict[int, list[tuple[int, str]]], names: dict[int, str], session: Session,
    exclude: list[str] | None = None,
) -> ConfusionOut:  # fmt: skip
    """themes: theme_id -> [(review_id, text)]. Retries once with feedback when the checks fail. `exclude` lists confusions
    already tried whose official documents did not answer them: a different one is asked for."""
    blocks = "\n\n".join(f"Theme {tid} ({names[tid]}):\n{_reviews_block(rows)}" for tid, rows in themes.items())
    if exclude:
        blocks += (
            "\n\nAlready tried (the official fund, KYC and fee documents do NOT answer these, pick a different confusion, "
            "ideally one about mutual fund investing, SIPs, redemption, KYC or charges that public documents explain):\n"
            + "\n".join(f"- {x}" for x in exclude)
        )
    allowed = {tid: {rid for rid, _ in rows} for tid, rows in themes.items()}
    feedback = ""
    for _attempt in range(2):
        out = llm.structured(
            agent="confusion", subject=("weekly_run", run_id), system=load("weekly_confusion_system"),
            user=blocks + feedback, schema=ConfusionOut, effort="medium", session=session, max_tokens=3000,
        )  # fmt: skip
        problems = []
        ids = set(out.evidence_review_ids)
        if out.theme_id not in allowed:
            problems.append("theme_id is not one of the themes")
        elif len(ids) < 3 or not ids <= allowed[out.theme_id]:
            problems.append("evidence_review_ids need at least 3 ids that all belong to the chosen theme")
        if re.search(r"\d", out.statement) or output_banned(out.statement):
            problems.append("the statement must contain no numbers and no advice wording")
        if not problems:
            return out
        feedback = "\n\nYour previous answer was rejected: " + "; ".join(problems) + ". Fix it."
    raise StepFailed("confusion failed its checks twice")


def write_pulse_parts(
    *, run_id: int, summary: str, confusion: str, repeated: list[str], candidates: dict[int, str], feedback: str = "", session: Session
) -> PulseParts:  # fmt: skip
    rep = "\n".join(f"- {r}" for r in repeated) or "none"
    quotes = _reviews_block(sorted(candidates.items()))
    user = f"{summary}\n\nRecurring confusion: {confusion}\n\nRepeated support questions:\n{rep}\n\nQuote candidates:\n{quotes}{feedback}"
    return llm.structured(
        agent="pulse_writer", subject=("weekly_run", run_id), system=load("weekly_pulse_system"), user=user,
        schema=PulseParts, effort="medium", session=session, max_tokens=3000,
    )  # fmt: skip
