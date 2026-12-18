"""Explainer mode of the RAG agent (impl 10.4): a canonical factual explainer, <= 6 bullets, 2 official sources."""

from typing import Any

from sqlalchemy.orm import Session

from app.agents.prompts import load
from app.agents.rag_agent import Toolbox
from app.llm import client as llm
from app.retrieval.search import Hit
from app.retrieval.sources import Allowlist
from app.scope.validators import numbers_grounded, output_banned

from .steps import ExplainerDraft, RelevanceVerdict, StepFailed

MAX_ATTEMPTS = 2  # one repair turn

MAX_BULLETS = 6


def validate_explainer(draft: ExplainerDraft, seen: dict[str, Hit]) -> list[str]:
    problems = []
    if not 1 <= len(draft.bullets) <= MAX_BULLETS:
        problems.append(f"need 1 to {MAX_BULLETS} bullets")
    unknown = [b.chunk_id for b in draft.bullets if b.chunk_id not in seen]
    if unknown:
        problems.append("a bullet cites a chunk you never read")
        return problems
    if len({seen[b.chunk_id].url for b in draft.bullets}) < 2:
        problems.append("bullets must cite chunks from at least 2 different official documents")
    for b in draft.bullets:
        if numbers_grounded([b.text], [seen[b.chunk_id].text]):
            problems.append("a number in a bullet is not in its cited chunk")
        if output_banned(b.text):
            problems.append("a bullet contains banned wording")
        if getattr(seen[b.chunk_id], "volatile", False):
            problems.append("a bullet cites a volatile chunk (R14)")
    return problems


def judge_relevance(*, run_id: int, confusion: str, draft: ExplainerDraft, session: Session) -> RelevanceVerdict:
    """Independent check (a different model family than the writer) that the bullets answer THIS confusion. Found live:
    complaints about the broker's own stock-trading charges got an explainer built from mutual fund scheme documents.
    Embedding similarity could not separate such pairs from good ones (0.62-0.71 vs 0.54-0.84)."""
    nl = chr(10)
    bullets = nl.join(f"{i}. {b.text}" for i, b in enumerate(draft.bullets, 1))
    return llm.structured(
        agent="reviewer", subject=("weekly_run", run_id), system=load("explainer_relevance_system"),
        user=f"Confusion: {confusion}{nl}{nl}Explainer title: {draft.title}{nl}Bullets:{nl}{bullets}",
        schema=RelevanceVerdict, effort="low", session=session, max_tokens=1500,
    )  # fmt: skip


def build_explainer(
    *, run_id: int, confusion: str, store: Any, allowlist: Allowlist, session: Session
) -> tuple[ExplainerDraft, dict[str, Hit]]:
    """Retrieval is done in code (local hybrid search + cross-encoder, no LLM), so the writer needs ONE tool-free call
    instead of a search loop: typically 1 writer call + 1 relevance check, 2 + 1 when a repair turn is needed."""
    tb = Toolbox(store, allowlist)
    # The confusions come from reviews of the Groww app, so Groww's own pricing and help pages are the primary sources.
    context = tb.context(confusion, prefer_host="groww.in")
    if not context:
        raise StepFailed("no official document excerpt is available for this confusion")
    problems: list[str] = []
    feedback = ""
    for _attempt in range(MAX_ATTEMPTS):
        try:
            draft = llm.structured(
                agent="explainer", subject=("weekly_run", run_id), system=load("weekly_explainer_system"),
                user=f"Confusion to explain: {confusion}\n\nOfficial excerpts:\n\n{context}{feedback}",
                schema=ExplainerDraft, effort="medium", session=session, max_tokens=3000,
            )  # fmt: skip
        except llm.LLMOutputInvalid:
            problems = ["the reply was not valid JSON for the schema"]
            feedback = "\n\nYour last message was not valid JSON for the schema."
            continue
        if not draft.bullets:  # the prompt allows this: the documents do not support an explainer
            raise StepFailed("the official documents do not support an explainer for this confusion")
        problems = validate_explainer(draft, tb.seen)
        if not problems:
            verdict = judge_relevance(run_id=run_id, confusion=confusion, draft=draft, session=session)
            if not verdict.directly_answers:
                raise StepFailed(f"the official documents do not answer this confusion: {verdict.reason[:200]}")
            off = {i for i in verdict.off_topic_bullets if 1 <= i <= len(draft.bullets)}
            if not off:
                return draft, tb.seen
            kept = [b for i, b in enumerate(draft.bullets, 1) if i not in off]
            problems = ["every bullet was off-topic"]
            if kept:
                trimmed = draft.model_copy(update={"bullets": kept})
                problems = validate_explainer(trimmed, tb.seen)
                if not problems:
                    return trimmed, tb.seen
            feedback = (
                f"\n\nBullets {sorted(off)} were removed as not about the confusion ({verdict.reason[:160]}). "
                "Rewrite the explainer using only excerpts that directly address it, citing at least 2 documents."
            )
            continue
        feedback = "\n\nYour previous explainer was rejected: " + "; ".join(problems) + ". Fix it."
    raise StepFailed("explainer failed its checks twice: " + "; ".join(sorted(set(problems))))
