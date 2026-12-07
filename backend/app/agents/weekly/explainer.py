"""Explainer mode of the RAG agent (impl 10.4): a canonical factual explainer, <= 6 bullets, 2 official sources."""

from typing import Any

from sqlalchemy.orm import Session

from app.agents.prompts import load
from app.agents.rag_agent import CORPUS_TOOLS, MAX_TOOL_CALLS, Toolbox
from app.llm import client as llm
from app.retrieval.search import Hit
from app.retrieval.sources import Allowlist
from app.scope.validators import numbers_grounded, output_banned

from .steps import ExplainerDraft, StepFailed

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


def build_explainer(
    *, run_id: int, confusion: str, store: Any, allowlist: Allowlist, session: Session
) -> tuple[ExplainerDraft, dict[str, Hit]]:
    tb = Toolbox(store, allowlist)
    calls = {"n": 0}

    def handler(name: str) -> Any:
        def run(args: dict[str, Any]) -> str:
            calls["n"] += 1
            return (
                "Tool budget exhausted. Write the explainer now." if calls["n"] > MAX_TOOL_CALLS else tb.run(name, args)
            )

        return run

    handlers = {t["name"]: handler(t["name"]) for t in CORPUS_TOOLS}
    feedback = ""
    for _attempt in range(2):  # one repair turn
        res = llm.agent_turn(
            agent="explainer", subject=("weekly_run", run_id), system=load("weekly_explainer_system"),
            user=f"Confusion to explain: {confusion}{feedback}", tools=CORPUS_TOOLS, handlers=handlers, effort="medium",
            max_steps=MAX_TOOL_CALLS + 2, session=session, output_schema=ExplainerDraft,
        )  # fmt: skip
        try:
            draft = ExplainerDraft.model_validate_json(res.text)
        except ValueError:
            feedback = "\n\nYour last message was not valid JSON for the schema."
            continue
        problems = validate_explainer(draft, tb.seen)
        if not problems:
            return draft, tb.seen
        feedback = "\n\nYour previous explainer was rejected: " + "; ".join(problems) + ". Fix it."
    raise StepFailed("explainer failed its checks twice")
