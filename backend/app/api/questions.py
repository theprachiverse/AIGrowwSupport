import csv
import io
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import DB
from app.auth import require
from app.db.models import AuditLog, Draft, Question, ReviewerFlag
from app.pipelines.draft_actions import User
from app.pipelines.questions import create_question

router = APIRouter()
MAX_IMPORT_ROWS = 200


class QuestionIn(BaseModel):
    text: str = Field(min_length=3, max_length=1000)


@router.post("/questions", status_code=201)
def post_question(body: QuestionIn, s: DB, user: User = Depends(require("support"))) -> dict[str, object]:
    q = create_question(s, body.text)  # redaction happens here, at the edge: the raw text goes no further
    s.add(
        AuditLog(
            actor=user.email, entity="question", entity_id=q.id, action="created", meta={"pii_types": list(q.pii_types)}
        )
    )
    s.commit()
    return {"id": q.id, "pii_redacted": q.pii_redacted}


@router.post("/questions/import", status_code=201)
def import_questions(file: UploadFile, s: DB, user: User = Depends(require("support"))) -> dict[str, int]:
    """CSV with a `question` (or `text`) column, at most 200 rows. Each row is redacted like a typed question."""
    rows = list(csv.DictReader(io.TextIOWrapper(file.file, encoding="utf-8-sig")))
    if not rows or not ({"question", "text"} & set(rows[0])):
        raise HTTPException(422, "CSV needs a 'question' or 'text' column")
    if len(rows) > MAX_IMPORT_ROWS:
        raise HTTPException(413, f"at most {MAX_IMPORT_ROWS} rows per import")
    created = skipped = 0
    for r in rows:
        text = (r.get("question") or r.get("text") or "").strip()
        if len(text) < 3 or len(text) > 1000:
            skipped += 1
            continue
        q = create_question(s, text)
        s.add(AuditLog(actor=user.email, entity="question", entity_id=q.id, action="imported"))
        created += 1
    s.commit()
    return {"created": created, "skipped": skipped}


@router.get("/queue")
def queue(s: DB, status: str = "ready", _user: User = Depends(require("support"))) -> list[dict[str, Any]]:
    if status == "queued":  # questions the worker has not drafted yet
        qs = s.scalars(
            select(Question).where(Question.status.in_(("queued", "processing"))).order_by(Question.id)
        ).all()
        return [{"question": _question(q), "draft": None, "flags": []} for q in qs]
    rows = s.execute(
        select(Question, Draft)
        .join(Draft, Draft.question_id == Question.id)
        .where(Draft.status == status)
        .order_by(Question.received_at, Question.id)
    ).all()
    out: list[dict[str, Any]] = []
    for q, d in rows:
        flags = s.scalars(select(ReviewerFlag).where(ReviewerFlag.draft_id == d.id)).all()
        out.append({
            "question": _question(q),
            "draft": {"id": d.id, "route": d.route, "status": d.status, "version": d.version, "body": d.body, "citation_url": d.citation_url,
                      "footer": d.footer, "routing_note": d.routing_note, "explainer_code": _code(s, d.explainer_id)},
            "flags": [{"code": f.code, "message": f.message, "layer": f.layer} for f in flags]
            + ([{"code": "pii_redacted", "message": "PII removed from question", "layer": "privacy"}] if q.pii_redacted else []),
        })  # fmt: skip
    return out


def _question(q: Question) -> dict[str, object]:
    return {"id": q.id, "text": q.text, "received_at": q.received_at, "pii_redacted": q.pii_redacted}


def _code(s: DB, explainer_id: int | None) -> str | None:
    from app.db.models import Explainer

    ex = s.get(Explainer, explainer_id) if explainer_id else None
    return ex.code if ex else None
