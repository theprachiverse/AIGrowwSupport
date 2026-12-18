"""The response loop job: Orchestrator -> Agentic RAG -> Reviewer -> a draft for every question (impl 9.6).

A question always ends with a draft (an answer, a refusal template, or a not-covered message). LLM refusals and
reviewer policy flags swap the draft for a pre-approved template and mark it `flagged`.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session, sessionmaker

from app.agents import orchestrator, rag_agent, reviewer
from app.agents.orchestrator import RouteDecision
from app.agents.rag_agent import RagResult
from app.db.base import make_session_factory
from app.db.models import AuditLog, Claim, Draft, DraftVersion, ExplainerUsage, Question, ReviewerFlag
from app.jobs.handlers import register
from app.llm.client import LLMRefusal
from app.privacy.types import PIILeakError, assert_clean
from app.retrieval.persist import ensure_chunk, vector_of
from app.retrieval.sources import Allowlist
from app.scope.templates import RenderedDraft, render_answer, render_template
from app.settings import settings

log = logging.getLogger("response_loop")

# Hooks run after a draft is persisted (Phase 8 registers cluster assignment here).
AFTER_DRAFT: list[Callable[[Session, Question, "Outcome"], None]] = []


@dataclass
class Outcome:
    route: str
    draft: RenderedDraft
    decision: RouteDecision
    rag: RagResult | None
    review: reviewer.ReviewOutcome
    status: str  # ready | flagged


def _today() -> date:
    return datetime.now(ZoneInfo(settings.tz_name)).date()


def _build_from_rag(rag: RagResult, today: date, allow: Allowlist) -> tuple[RenderedDraft, str]:
    if rag.answer.status == "answered" and rag.cited is not None:
        h = rag.cited
        return render_answer(rag.answer.answer_sentences, h.url, h.page, h.as_of or today), rag.route
    docs = rag.answer.docs_searched
    d = render_template("FALLBACK_NOT_COVERED", today, docs=docs)
    if rag.primary_url and allow.is_allowed(rag.primary_url):  # R8: link the primary document attempted
        d = RenderedDraft(d.body, rag.primary_url, d.footer)
    return d, "FALLBACK_NOT_COVERED"


def routing_note(route: str, dec: RouteDecision, rag: RagResult | None, rev: reviewer.ReviewOutcome) -> str:
    agents = {
        "FACTUAL_LOOKUP": "Orchestrator → Agentic RAG → Reviewer", "CANONICAL_REUSE": "Orchestrator → Agentic RAG (canonical) → Reviewer",
        "FALLBACK_NOT_COVERED": "Orchestrator → Agentic RAG → Reviewer",
    }.get(route, "Orchestrator (deterministic guard) → Reviewer" if dec.guard else "Orchestrator → Reviewer")  # fmt: skip
    lines = [f"Route: {route} · Agents: {agents}", f"Why: {dec.why}"]
    if rag is not None:
        if rag.route == "CANONICAL_REUSE" and rag.canonical:
            lines.append(f"Retrieval: reused canonical explainer {rag.canonical.code or rag.canonical.explainer_id} "
                         f"(similarity {rag.canonical.similarity:.2f} ≥ 0.80)")  # fmt: skip
        else:
            best = f"{rag.best_canonical:.2f}" if rag.best_canonical is not None else "none"
            cited = rag.cited.chunk_id if rag.cited else "nothing"
            lines.append(
                f"Retrieval: {rag.prefetched} chunks prefetched + {rag.corpus_tool_calls} corpus tool calls; "
                f"no canonical match (best {best} < 0.80); cited {cited}"
            )
    non_info = [f for f in rev.flags if f.code not in reviewer.INFO_CODES]
    lines.append(
        f"Review: {len(non_info)} flag{'s' if len(non_info) != 1 else ''}"
        + (f" ({', '.join(f.code for f in non_info)})" if non_info else "")
    )
    return "\n".join(lines)


def _safe_template(action: str, today: date) -> tuple[RenderedDraft, str]:
    route = {"refuse_advice": "REFUSE_ADVICE", "not_covered": "FALLBACK_NOT_COVERED", "model_refused": "MODEL_REFUSED"}[
        action
    ]
    return render_template(route, today), ("REFUSE_ADVICE" if route == "MODEL_REFUSED" else route)


def run_pipeline(
    session: Session, q: Question, *, store: Any, allowlist: Allowlist, today: date | None = None
) -> Outcome:
    today = today or _today()
    text = str(q.text)
    try:
        dec = orchestrator.decide(text, question_id=q.id, pii_redacted=q.pii_redacted, session=session)
    except LLMRefusal:
        dec = RouteDecision("REFUSE_ADVICE", None, "model refused to classify")
        draft, route = _safe_template("model_refused", today)
        rev = reviewer.review(question_id=q.id, question_text=text, draft=draft, route=route, chunk_texts=[],
                              allowlist=allowlist, pii_redacted=q.pii_redacted, session=session)  # fmt: skip
        rev.flags.append(reviewer.Flag("model_refused", "llm", "Model declined this request"))
        return Outcome(route, draft, dec, None, rev, "flagged")

    rag: RagResult | None = None
    chunk_texts: list[str] = []
    refused = False
    try:
        if dec.route == "FACTUAL":
            assert dec.cls is not None
            rag = rag_agent.answer(text, dec.cls, question_id=q.id, store=store, allowlist=allowlist, session=session)
            draft, route = _build_from_rag(rag, today, allowlist)
            chunk_texts = rag.chunk_texts
        else:
            route = dec.route
            draft = render_template(route, today)
        rev = reviewer.review(question_id=q.id, question_text=text, draft=draft, route=route, chunk_texts=chunk_texts,
                              allowlist=allowlist, pii_redacted=q.pii_redacted, session=session)  # fmt: skip
        if rev.action == "regenerate" and rag is not None and dec.cls is not None:  # exactly ONE regeneration
            fb = "; ".join(f.message for f in rev.flags if f.code in reviewer.FIXABLE_CODES)
            rag = rag_agent.answer(
                text, dec.cls, question_id=q.id, store=store, allowlist=allowlist, session=session, feedback=fb
            )
            draft, route = _build_from_rag(rag, today, allowlist)
            chunk_texts = rag.chunk_texts
            rev = reviewer.review(question_id=q.id, question_text=text, draft=draft, route=route, chunk_texts=chunk_texts,
                                  allowlist=allowlist, pii_redacted=q.pii_redacted, session=session)  # fmt: skip
    except LLMRefusal:
        refused = True
        draft, route = _safe_template("model_refused", today)
        rev = reviewer.review(question_id=q.id, question_text=text, draft=draft, route=route, chunk_texts=[],
                              allowlist=allowlist, pii_redacted=q.pii_redacted, session=session)  # fmt: skip
        rev.flags.append(reviewer.Flag("model_refused", "llm", "Model declined this request"))
    except PIILeakError:
        # The model's own answer (or the reviewer's output) held personal-data-looking text, typically an official
        # helpline number or a 6-digit figure the firewall cannot tell from an OTP. It must not be stored or shown:
        # answer with the pre-approved "not covered" text and flag the draft for a human instead of failing the job.
        refused = True  # skip the reviewer-action override below; the safe template is already chosen
        draft, route = _safe_template("not_covered", today)
        rev = reviewer.review(question_id=q.id, question_text=text, draft=draft, route=route, chunk_texts=[],
                              allowlist=allowlist, pii_redacted=q.pii_redacted, session=session)  # fmt: skip
        rev.flags.append(
            reviewer.Flag("pii_blocked", "privacy", "Answer withheld: it contained personal-data patterns")
        )

    if not refused and rev.action in ("refuse_advice", "not_covered", "regenerate"):
        action = "not_covered" if rev.action == "regenerate" else rev.action  # still failing after one retry
        draft, route = _safe_template(action, today)
        if action == "not_covered" and rag is not None:
            draft = render_template("FALLBACK_NOT_COVERED", today, docs=rag.answer.docs_searched)
    status = "ready" if all(f.code in reviewer.INFO_CODES for f in rev.flags) else "flagged"
    return Outcome(route, draft, dec, rag, rev, status)


def persist_draft(session: Session, q: Question, out: Outcome, store: Any) -> Draft:
    body = assert_clean(out.draft.body, what="draft body")
    note = routing_note(out.route, out.decision, out.rag, out.review)
    d = Draft(
        question_id=q.id, route=out.route, body=body, citation_url=out.draft.citation_url, footer=out.draft.footer,
        routing_note=note, docs_searched=(out.rag.answer.docs_searched if out.rag else None), status=out.status,
        explainer_id=(out.rag.canonical.explainer_id if out.rag and out.rag.canonical and out.route == "CANONICAL_REUSE" else None),
    )  # fmt: skip
    session.add(d)
    session.flush()
    session.add(DraftVersion(draft_id=d.id, version=1, body=body, edited_by="system"))
    if out.rag and out.route in ("FACTUAL_LOOKUP", "CANONICAL_REUSE"):
        for c in out.rag.answer.claims:
            hit = store.get(c.chunk_id)
            if hit is None:
                continue
            ensure_chunk(session, hit, vector_of(store, hit))
            session.add(Claim(draft_id=d.id, text=assert_clean(c.text, what="claim"), chunk_id=c.chunk_id))
    for f in out.review.flags:
        session.add(
            ReviewerFlag(
                draft_id=d.id, code=f.code, message=assert_clean(f.message or f.code, what="flag"), layer=f.layer
            )
        )
    if out.route == "CANONICAL_REUSE" and out.rag and out.rag.canonical:
        session.add(
            ExplainerUsage(
                explainer_id=out.rag.canonical.explainer_id, question_id=q.id, similarity=out.rag.canonical.similarity
            )
        )
    if out.decision.cls:
        q.intent, q.topic, q.scheme = out.decision.cls.intent, out.decision.cls.topic, out.decision.cls.scheme
    session.flush()
    return d


def respond(
    question_id: int,
    *,
    factory: sessionmaker[Session] | None = None,
    store: Any = None,
    allowlist: Allowlist | None = None,
) -> None:
    """Job handler. Idempotent: only a `queued` question is processed; a failure re-queues it for the retry."""
    factory = factory or make_session_factory()
    if store is None or allowlist is None:
        from app.retrieval.runtime import get_allowlist, get_store

        store, allowlist = store or get_store(), allowlist or get_allowlist()
    with factory() as s, s.begin():
        q = s.get(Question, question_id, with_for_update=True)
        if q is None or q.status not in (
            "queued",
            "processing",
        ):  # "processing" = a worker died mid-run; the retry resumes it
            return
        q.status = "processing"
    try:
        with factory() as s, s.begin():
            q = s.get(Question, question_id)
            assert q is not None
            out = run_pipeline(s, q, store=store, allowlist=allowlist)
            persist_draft(s, q, out, store)
            q.status = "drafted"
            s.add(AuditLog(actor="system", entity="question", entity_id=q.id, action="drafted", to_status=out.status))
            for hook in AFTER_DRAFT:
                hook(s, q, out)
    except Exception:
        with factory() as s, s.begin():
            q = s.get(Question, question_id)
            if q is not None:
                q.status = "queued"  # so the job retry can run again; the queue's max_attempts bounds it
        raise


from app.pipelines import connect  # noqa: E402

AFTER_DRAFT.append(connect.after_draft)
register("respond")(lambda question_id: respond(question_id))
