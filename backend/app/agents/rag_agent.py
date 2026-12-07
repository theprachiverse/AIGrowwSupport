"""Agentic RAG agent (impl 9.3).

R1: the canonical-explainer search runs in CODE before the agent, every time. A match >= 0.80 sends the question to
CANONICAL_REUSE (read-only access to the explainer's bullets); otherwise to FACTUAL_LOOKUP with corpus tools.
Only chunks whose URL is on the allowlist are ever shown to the agent, so nothing it cites can be off-list.
After the agent: grounding checks (numbers verbatim in the cited chunks, single source) with ONE repair turn,
then FALLBACK_NOT_COVERED.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.llm import client as llm
from app.llm.client import StrictModel
from app.retrieval import embed
from app.retrieval.canonical import CANONICAL_THRESHOLD, CanonicalHit, canonical_search
from app.retrieval.search import Hit
from app.retrieval.sources import Allowlist
from app.scope.validators import numbers_grounded, single_source

from .orchestrator import Classification
from .prompts import load

MAX_TOOL_CALLS = 6
Route = Literal["FACTUAL_LOOKUP", "CANONICAL_REUSE", "FALLBACK_NOT_COVERED"]


class Claim(StrictModel):
    text: str
    chunk_id: str


class RagAnswer(StrictModel):
    status: Literal["answered", "not_covered"]
    answer_sentences: list[str]
    citation_chunk_id: str | None
    claims: list[Claim]
    docs_searched: list[str]


def _tool(name: str, description: str, props: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": name, "description": description, "strict": True,
        "input_schema": {"type": "object", "additionalProperties": False, "properties": props, "required": list(props)},
    }  # fmt: skip


_NULLABLE = {"type": ["string", "null"]}
CORPUS_TOOLS = [
    _tool("list_corpus_documents", "List official documents available, optionally filtered by topic.", {"topic": _NULLABLE}),
    _tool("search_corpus", "Hybrid search over official documents. Returns chunk ids, titles and short excerpts.",
          {"query": {"type": "string"}, "scheme": _NULLABLE}),
    _tool("read_chunk", "Read the full text of one chunk and its neighbours.", {"chunk_id": {"type": "string"}}),
    _tool("report_insufficient", "Call when no chunk directly states the needed fact. List every document you searched.",
          {"docs_searched": {"type": "array", "items": {"type": "string"}}}),
]  # fmt: skip
CANONICAL_TOOLS = [
    _tool(
        "read_canonical", "Read the bullets of the matched canonical explainer.", {"explainer_id": {"type": "integer"}}
    )
]


@dataclass
class RagResult:
    route: Route
    answer: RagAnswer
    canonical: CanonicalHit | None = None
    corpus_tool_calls: int = 0
    chunk_texts: list[str] = field(default_factory=list)
    cited: Hit | None = None
    best_canonical: float | None = None
    repaired: bool = False
    primary_url: str | None = None  # first allowlisted document shown to the agent (link for fallback replies)


class Toolbox:
    """Read-only tools over the corpus store. Records the documents touched and every chunk shown."""

    def __init__(self, store: Any, allowlist: Allowlist) -> None:
        self.store, self.allow = store, allowlist
        self.docs: set[str] = set()
        self.seen: dict[str, Hit] = {}

    def _show(self, hits: list[Hit]) -> list[Hit]:
        ok = [h for h in hits if self.allow.is_allowed(h.url)]
        for h in ok:
            self.docs.add(h.title)
            self.seen[h.chunk_id] = h
        return ok

    def run(self, name: str, args: dict[str, Any]) -> str:
        if name == "search_corpus":
            hits = self._show(self.store.search(str(args["query"]), k=8, scheme=args.get("scheme")))[:5]
            return json.dumps([{"chunk_id": h.chunk_id, "title": h.title, "excerpt": h.text[:300]} for h in hits])
        if name == "list_corpus_documents":
            hits = self._show(self.store.search(str(args.get("topic") or "overview"), k=12))
            return json.dumps(sorted({h.title for h in hits})[:10])
        if name == "read_chunk":
            h = self.store.get(str(args["chunk_id"]))
            if h is None or not self.allow.is_allowed(h.url):
                return "chunk not found"
            self._show([h, *self.store.neighbours(h.chunk_id)])
            return json.dumps({"chunk_id": h.chunk_id, "title": h.title, "text": h.text,
                               "neighbours": [n.text[:600] for n in self.store.neighbours(h.chunk_id)]})  # fmt: skip
        if name == "report_insufficient":
            self.docs.update(str(d) for d in args.get("docs_searched", []))
            return "recorded"
        return "unknown tool"


def _parse(text: str) -> RagAnswer | None:
    try:
        return RagAnswer.model_validate_json(text)
    except ValidationError:
        return None


def _problems(ans: RagAnswer, tb: Toolbox, route: Route, canon_text: list[str]) -> tuple[str | None, list[str]]:
    """(problem description, chunk texts used) for an answered result; None when grounded."""
    if ans.status != "answered":
        return None, []
    ids = [c.chunk_id for c in ans.claims] + ([ans.citation_chunk_id] if ans.citation_chunk_id else [])
    if not ans.citation_chunk_id or not ans.answer_sentences:
        return "answered without a citation_chunk_id", []
    unknown = [i for i in ids if i not in tb.seen and route == "FACTUAL_LOOKUP"]
    if unknown:
        return "your claims cite chunk ids you never read", []
    texts = [tb.seen[i].text for i in ids if i in tb.seen] if route == "FACTUAL_LOOKUP" else canon_text
    if route == "FACTUAL_LOOKUP" and not single_source(ids, lambda i: tb.seen[i].url):
        return "your claims span more than one source document; narrow the answer to one", texts
    missing = numbers_grounded(ans.answer_sentences, texts)
    if missing:
        return f"your answer used numbers not in the cited chunk: {', '.join(missing[:4])}", texts
    return None, texts


def answer(
    question: str, cls: Classification, *, question_id: int, store: Any, allowlist: Allowlist, session: Session,
    feedback: str | None = None,
) -> RagResult:  # fmt: skip
    qtext = cls.canonical_question or question
    qvec = embed.embed_query(qtext)
    hits = canonical_search(session, qvec, k=3)
    best = hits[0].similarity if hits else None
    tb = Toolbox(store, allowlist)
    if hits and best is not None and best >= CANONICAL_THRESHOLD:
        route: Route = "CANONICAL_REUSE"
        tools, system = CANONICAL_TOOLS, load("rag_canonical_system")
        bullets = [h for h in hits if h.explainer_id == hits[0].explainer_id]
        canon_text = [h.text for h in bullets]
        context = f"Matched canonical explainer id {hits[0].explainer_id} (similarity {best:.2f}). Bullets are available via read_canonical."
        handlers = {"read_canonical": lambda a: json.dumps([{"text": b.text, "chunk_id": b.chunk_id} for b in bullets])}
        for b in bullets:  # canonical bullets may cite chunks the agent has not read in this run
            if b.chunk_id and (h := store.get(b.chunk_id)):
                tb.seen[b.chunk_id] = h
    else:
        route, tools, system = "FACTUAL_LOOKUP", CORPUS_TOOLS, load("rag_system")
        canon_text = []
        context = (
            f"No canonical explainer matched (best {best:.2f} < {CANONICAL_THRESHOLD})."
            if best is not None
            else "No canonical explainers exist yet."
        )
        calls = {"n": 0}

        def corpus_handler(name: str) -> Callable[[dict[str, Any]], str]:
            def run(args: dict[str, Any]) -> str:
                calls["n"] += 1
                if calls["n"] > MAX_TOOL_CALLS:
                    return "Tool budget exhausted. Give your final answer now, or not_covered."
                return tb.run(name, args)

            return run

        handlers = {t["name"]: corpus_handler(t["name"]) for t in CORPUS_TOOLS}

    user = f"Question: {question}\nTopic: {cls.topic}\nContext: {context}"
    if feedback:
        user += f"\n\nA previous draft was rejected by the reviewer: {feedback}. Answer again, fixing that."
    res = llm.agent_turn(
        agent="rag", subject=("question", question_id), system=system, user=user, tools=tools, handlers=handlers,
        effort="medium", max_steps=MAX_TOOL_CALLS + 2, session=session, output_schema=RagAnswer,
    )  # fmt: skip
    ans = _parse(res.text)
    repaired = False
    problem, texts = (None, []) if ans is None else _problems(ans, tb, route, canon_text)
    if ans is None:
        problem = "your final message was not valid JSON for the answer schema"
    if problem:  # ONE repair turn, then the fallback route
        repaired = True
        res = llm.agent_turn(
            agent="rag", subject=("question", question_id), system=system, tools=tools, handlers=handlers,
            user=f"{user}\n\nYour previous answer was rejected: {problem}. Fix it, or return not_covered.",
            effort="medium", max_steps=MAX_TOOL_CALLS + 2, session=session, output_schema=RagAnswer,
        )  # fmt: skip
        ans = _parse(res.text)
        problem, texts = (None, []) if ans is None else _problems(ans, tb, route, canon_text)
        if ans is None or problem:
            ans = RagAnswer(
                status="not_covered", answer_sentences=[], citation_chunk_id=None, claims=[], docs_searched=[]
            )
    assert ans is not None
    ans.docs_searched = sorted(set(ans.docs_searched) | tb.docs)
    final_route: Route = route if ans.status == "answered" else "FALLBACK_NOT_COVERED"
    cited = tb.seen.get(ans.citation_chunk_id or "")
    return RagResult(
        route=final_route, answer=ans, canonical=hits[0] if route == "CANONICAL_REUSE" else None,
        corpus_tool_calls=len(res.tool_calls) if route == "FACTUAL_LOOKUP" else 0, chunk_texts=texts, cited=cited,
        best_canonical=best, repaired=repaired,
        primary_url=next(iter(tb.seen.values())).url if tb.seen else None,
    )  # fmt: skip
