"""Connecting the loops (impl 12, PS 4.3).

- Response -> Weekly: factual questions are clustered by meaning; clusters asked >= 5 times in an ISO week are
  surfaced in the weekly pulse.
- Weekly -> Response: published explainers are searched first by the RAG agent (see retrieval/canonical.py).
"""

from dataclasses import dataclass

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Question, QuestionCluster
from app.retrieval import embed

CLUSTER_THRESHOLD = 0.85
REPEAT_THRESHOLD = 5


def assign_question_cluster(
    session: Session, q: Question, canonical_question: str, topic: str, scheme: str | None
) -> int:
    """Nearest existing cluster (cosine >= 0.85) or a new one. Only the redacted canonical text is stored."""
    from app.privacy import redact

    vec = embed.embed_query(canonical_question)
    clusters = list(session.scalars(select(QuestionCluster)))
    best, best_sim = None, 0.0
    if clusters:
        mat = np.asarray([c.embedding for c in clusters], dtype=np.float32)
        v = np.asarray(vec, dtype=np.float32)
        sims = mat @ v / (np.linalg.norm(mat, axis=1) * np.linalg.norm(v) + 1e-9)
        j = int(np.argmax(sims))
        best, best_sim = clusters[j], float(sims[j])
    if best is None or best_sim < CLUSTER_THRESHOLD:
        best = QuestionCluster(
            canonical_text=redact(canonical_question).text, topic=topic, scheme=scheme, embedding=vec
        )
        session.add(best)
        session.flush()
    q.cluster_id = best.id
    return int(best.id)


@dataclass(frozen=True)
class RepeatedQuestion:
    cluster_id: int
    canonical_text: str
    n: int


def repeated_questions(
    session: Session, iso_year: int, iso_week: int, threshold: int = REPEAT_THRESHOLD
) -> list[RepeatedQuestion]:
    rows = session.execute(
        select(Question.cluster_id, func.count())
        .where(Question.cluster_id.is_not(None), Question.iso_year == iso_year, Question.iso_week == iso_week)
        .group_by(Question.cluster_id)
        .having(func.count() >= threshold)
        .order_by(func.count().desc())
    ).all()
    out = []
    for cid, n in rows:
        c = session.get(QuestionCluster, cid)
        if c is not None and cid is not None:
            out.append(RepeatedQuestion(int(cid), str(c.canonical_text), int(n)))
    return out


def after_draft(session: Session, q: Question, outcome: object) -> None:
    """Response-loop hook: cluster factual questions so repeats can surface in the pulse."""
    if getattr(getattr(outcome, "decision", None), "route", None) == "APP_TROUBLE":
        # no classifier ran: one shared cluster, so five "can't log in" questions in a week still surface in the pulse
        assign_question_cluster(session, q, "The app is not working or I cannot log in", "app_login", None)
        return
    cls = getattr(getattr(outcome, "decision", None), "cls", None)
    if cls is not None and cls.intent == "factual":
        assign_question_cluster(session, q, cls.canonical_question, cls.topic, cls.scheme)
