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
from urllib.parse import urlsplit

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.llm import client as llm
from app.llm.client import StrictModel
from app.privacy.detectors import find_pii
from app.privacy.normalize import normalize
from app.retrieval import embed
from app.retrieval.canonical import CANONICAL_THRESHOLD, CanonicalHit, canonical_search
from app.retrieval.search import Hit
from app.retrieval.sources import Allowlist
from app.scope.validators import numbers_grounded, single_source

from .orchestrator import Classification
from .prompts import load

MAX_TOOL_CALLS = 6
PREFETCH_CHUNKS, PREFETCH_CHARS, EXCERPT_CHARS = 4, 900, 300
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
    prefetched: int = 0  # chunks put in the first prompt (a typical question then needs ONE model call, not 3-4)
    pii_skipped: int = 0  # chunks withheld from the model because the PII firewall would have blocked the prompt


def _on_host(url: str, host: str) -> bool:
    h = (urlsplit(url).hostname or "").lower()
    return h == host or h.endswith("." + host)


def _asks_about_groww(question: str) -> bool:
    return "groww" in question.lower()


def _pii_free(text: str) -> bool:
    return not find_pii(normalize(text))


class Toolbox:
    """Read-only tools over the corpus store. Records the documents touched and every chunk shown.

    Official pages carry helpline numbers, e-mail addresses and 6-digit figures that the PII firewall (built for user
    input) flags; about 7% of real questions retrieve such a chunk. The LLM wrapper refuses to send flagged text, which
    would crash the question, so a chunk is withheld here unless the exact text shown is clean.
    """

    def __init__(self, store: Any, allowlist: Allowlist) -> None:
        self.store, self.allow = store, allowlist
        self.docs: dict[str, None] = {}  # titles in the order they were retrieved: best match first
        self.seen: dict[str, Hit] = {}
        self.pii_skipped = 0

    def _show(self, hits: list[Hit]) -> list[Hit]:
        ok = [h for h in hits if self.allow.is_allowed(h.url)]
        for h in ok:
            self.docs.setdefault(h.title)
            self.seen[h.chunk_id] = h
        return ok

    def _visible(self, hits: list[Hit], chars: int, limit: int | None = None) -> list[Hit]:
        """Allowlisted hits whose shown text (first `chars` characters) is PII-free, registered as seen."""
        out: list[Hit] = []
        for h in hits:
            if not self.allow.is_allowed(h.url):
                continue
            if not _pii_free(h.text[:chars]):
                self.pii_skipped += 1
                continue
            out.append(h)
            if limit is not None and len(out) == limit:
                break
        return self._show(out)

    def prefetch(self, query: str, scheme: str | None = None, *, prefer_host: str | None = None) -> str:
        """The best chunks for `query`, ready to paste into the first prompt ('' when nothing usable).
        With `prefer_host`, chunks from that host (and its subdomains) come first, in their own ranking order."""
        found = self.store.search(query, k=8, scheme=scheme)
        if prefer_host:  # stable: only moves the host's chunks ahead of the rest
            found = sorted(found, key=lambda h: not _on_host(h.url, prefer_host))
        hits = self._visible(found, PREFETCH_CHARS, PREFETCH_CHUNKS)
        return "\n\n".join(f"[chunk_id: {h.chunk_id}] {h.title}\n{h.text[:PREFETCH_CHARS]}" for h in hits)

    def context(
        self,
        query: str,
        *,
        limit: int = 6,
        per_doc: int = 2,
        chars: int = 1200,
        pool: int = 40,
        prefer_host: str | None = None,
        prefer_limit: int = 4,
    ) -> str:
        """Excerpts for a prompt, chosen in code (local hybrid search + cross-encoder rerank, no LLM call): the best
        chunks for `query`, at most `per_doc` from one document so several official documents are represented.
        With `prefer_host`, up to `prefer_limit` chunks from that host come first (the cross-encoder ranked a no-cost-EMI
        blog above the broker's own pricing page for "hidden charges"), then the best of the rest fill up to `limit`.
        Only the chunks returned here are registered as seen, so a model can cite nothing it was not shown."""
        preferred: list[Hit] = []
        others: list[Hit] = []
        per_url: dict[str, int] = {}
        for h in self.store.search(query, k=pool):
            if not self.allow.is_allowed(h.url) or per_url.get(h.url, 0) >= per_doc:
                continue
            if not _pii_free(h.text[:chars]):
                self.pii_skipped += 1
                continue
            per_url[h.url] = per_url.get(h.url, 0) + 1
            is_preferred = bool(prefer_host) and (urlsplit(h.url).hostname or "").endswith(str(prefer_host))
            (preferred if is_preferred else others).append(h)
        chosen = preferred[:prefer_limit]
        chosen += others[: max(0, limit - len(chosen))]
        return "\n\n".join(f"[chunk_id: {h.chunk_id}] {h.title}\n{h.text[:chars]}" for h in self._show(chosen))

    def run(self, name: str, args: dict[str, Any]) -> str:
        if name == "search_corpus":
            hits = self._visible(
                self.store.search(str(args["query"]), k=8, scheme=args.get("scheme")), EXCERPT_CHARS, 5
            )
            return json.dumps(
                [{"chunk_id": h.chunk_id, "title": h.title, "excerpt": h.text[:EXCERPT_CHARS]} for h in hits]
            )
        if name == "list_corpus_documents":
            hits = self._visible(self.store.search(str(args.get("topic") or "overview"), k=12), EXCERPT_CHARS)
            return json.dumps(sorted({h.title for h in hits})[:10])
        if name == "read_chunk":
            h = self.store.get(str(args["chunk_id"]))
            if h is None or not self.allow.is_allowed(h.url):
                return "chunk not found"
            neighbours = self.store.neighbours(h.chunk_id)
            shown = [n for n in neighbours if _pii_free(n.text[:600])]
            if not _pii_free(h.text):
                self.pii_skipped += 1
                return "chunk not available"
            self._show([h, *shown])
            return json.dumps({"chunk_id": h.chunk_id, "title": h.title, "text": h.text,
                               "neighbours": [n.text[:600] for n in shown]})  # fmt: skip
        if name == "report_insufficient":
            self.docs.update(dict.fromkeys(str(d) for d in args.get("docs_searched", [])))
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
    prefetched = 0
    if route == "FACTUAL_LOOKUP":
        # a question about the platform itself ("what fees does Groww charge") is answered from the platform's own pages,
        # not from a fund house's scheme document that happens to mention fees
        found = tb.prefetch(qtext, cls.scheme, prefer_host="groww.in" if _asks_about_groww(question) else None)
        if found:
            prefetched = found.count("[chunk_id: ")
            user += (
                "\n\nSearch results already retrieved for this question (you may cite these chunk ids). If one chunk "
                "states the fact directly, answer now without any tool call; otherwise search again with a better "
                f"query.\n\n{found}"
            )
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
    ans.docs_searched = list(dict.fromkeys([*tb.docs, *ans.docs_searched]))  # retrieval order, not alphabetical
    final_route: Route = route if ans.status == "answered" else "FALLBACK_NOT_COVERED"
    cited = tb.seen.get(ans.citation_chunk_id or "")
    return RagResult(
        route=final_route, answer=ans, canonical=hits[0] if route == "CANONICAL_REUSE" else None,
        corpus_tool_calls=len(res.tool_calls) if route == "FACTUAL_LOOKUP" else 0, chunk_texts=texts, cited=cited,
        best_canonical=best, repaired=repaired, prefetched=prefetched, pii_skipped=tb.pii_skipped,
        primary_url=next(iter(tb.seen.values())).url if tb.seen else None,
    )  # fmt: skip
