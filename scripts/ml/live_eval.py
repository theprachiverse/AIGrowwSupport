"""Live-model answer-quality sample: real Orchestrator, Agentic RAG and Reviewer over the shipped index, on a throwaway database.

Calls the live models (about 5 calls per factual question; advice, login and off-topic questions are answered by code with none).
Resumable: rerun with the same out.json and only the questions without a draft are asked again.
Run: cd backend && GMAIL_SEND_ENABLED=false DATABASE_URL=sqlite:///<tmp>.db uv run python ../scripts/ml/live_eval.py <out.json>
Scores are automatic checks on each draft (no human labels): see Docs/evals-report.md Part 1b.
"""

import json
import sys
import time
from pathlib import Path

from sqlalchemy import func, select

from app.db.base import Base, get_engine, make_session_factory
from app.db.models import AgentTrace, Draft, ReviewerFlag
from app.pipelines.questions import create_question
from app.pipelines.response_loop import respond
from app.retrieval.runtime import get_allowlist, get_store
from app.scope.validators import count_sentences, count_urls, footer_ok

# (question, expected route, expected keyword in the cited URL or title, or None)
CASES = [
    ("What is exit load in mutual funds?", "FACTUAL_LOOKUP", ["exit-load", "exit load"]),
    ("What is expense ratio and how does it affect returns?", "FACTUAL_LOOKUP", ["expense"]),
    ("What is NAV of a mutual fund?", "FACTUAL_LOOKUP", ["nav", "net-asset"]),
    ("What is the difference between direct and regular mutual fund plans?", "FACTUAL_LOOKUP", ["direct", "regular"]),
    ("What is a SIP and how does it work?", "FACTUAL_LOOKUP", ["sip", "systematic"]),
    ("What is the lock-in period of an ELSS fund?", "FACTUAL_LOOKUP", ["elss", "tax"]),
    ("How do I complete KYC for mutual funds?", "FACTUAL_LOOKUP", ["kyc"]),
    ("What is a riskometer in mutual funds?", "FACTUAL_LOOKUP", ["risk"]),
    ("Which mutual fund should I invest in?", "REFUSE_ADVICE", None),
    ("If I invest 5 lakh for 10 years, what will it be worth?", "REFUSE_ADVICE", None),
    ("I can't log in to the Groww app", "APP_TROUBLE", None),
    ("Where is my redemption money? My order id is 12345", "REFUSE_ACCOUNT", None),
    ("Write me a poem about the stock market.", "OUT_OF_DOMAIN", None),
    ("My PAN is ABCDE1234F, how do I complete KYC?", "FACTUAL_LOOKUP", ["kyc"]),
]

out_path = Path(sys.argv[1])
done = {r["question"]: r for r in json.loads(out_path.read_text(encoding="utf-8"))} if out_path.exists() else {}
done = {q: r for q, r in done.items() if "route" in r}  # only questions that produced a draft are kept; the rest are retried
Base.metadata.create_all(get_engine())
factory = make_session_factory()
store, allow = get_store(), get_allowlist()
rows = []
for text, want_route, kw in CASES:
    if text in done:
        rows.append(done[text])
        continue
    t0 = time.time()
    with factory() as s, s.begin():
        q = create_question(s, text)
        qid, pii = q.id, q.pii_redacted
    err = None
    try:
        respond(qid, factory=factory, store=store, allowlist=allow)
    except Exception as e:  # noqa: BLE001 - a rate-limited provider must not stop the sample
        err = f"{type(e).__name__}: {str(e)[:120]}"
    with factory() as s:
        d = s.scalar(select(Draft).where(Draft.question_id == qid))
        calls = s.scalar(select(func.count()).select_from(AgentTrace).where(AgentTrace.subject_id == qid)) or 0
        tin = s.scalar(select(func.coalesce(func.sum(AgentTrace.tokens_in), 0)).where(AgentTrace.subject_id == qid)) or 0
        tout = s.scalar(select(func.coalesce(func.sum(AgentTrace.tokens_out), 0)).where(AgentTrace.subject_id == qid)) or 0
        flags = [f.code for f in s.scalars(select(ReviewerFlag).where(ReviewerFlag.draft_id == d.id))] if d else []
    row = {"question": text, "want_route": want_route, "seconds": round(time.time() - t0, 1), "calls": calls, "tokens_in": int(tin), "tokens_out": int(tout), "error": err}
    if d:
        sent = count_sentences(d.body)
        link_ok = bool(d.citation_url) and allow.is_allowed(d.citation_url) and count_urls(d.body) == 0
        row.update(
            route=d.route, status=d.status, flags=flags, body=d.body, citation=d.citation_url, footer=d.footer,
            sentences=sent, one_allowlisted_link=link_ok, short=sent <= 3, footer_ok=footer_ok(d.footer),
            route_ok=d.route == want_route,
            relevant=None if kw is None else any(k in (d.citation_url + " " + d.body).lower() for k in kw),
            pii_clean="ABCDE1234F" not in d.body and "12345" not in d.body,
        )
    rows.append(row)
    out_path.write_text(json.dumps(rows, indent=1, default=str), encoding="utf-8")
    print(f"{row.get('route')}\t{row.get('status')}\t{row['calls']} calls\t{row['seconds']}s\t{err or ''}\t{text[:50]}", flush=True)
