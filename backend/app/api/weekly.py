from datetime import date

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.api.deps import DB
from app.auth import require
from app.db.models import (
    AuditLog,
    Confusion,
    Explainer,
    PendingAction,
    Pulse,
    PulseQuote,
    Review,
    ReviewUpload,
    Theme,
    ThemeReview,
    WeeklyRun,
)
from app.jobs.queue import enqueue
from app.jobs.scheduler import previous_iso_week, today_in_tz
from app.pipelines.draft_actions import User
from app.pipelines.weekly import ingest

router = APIRouter()
MAX_UPLOAD_BYTES = 8 * 1024 * 1024


class RunIn(BaseModel):
    iso_year: int | None = Field(default=None, ge=2020, le=2100)
    iso_week: int | None = Field(default=None, ge=1, le=53)
    force: bool = False


@router.post("/weekly-runs", status_code=202)
def trigger(body: RunIn, s: DB, user: User = Depends(require("support"))) -> dict[str, object]:
    """Queue a weekly run for any ISO week (R16); defaults to the previous week. `force` makes a new revision."""
    if (body.iso_year is None) != (body.iso_week is None):
        raise HTTPException(422, "give both iso_year and iso_week, or neither")
    year, week = (body.iso_year, body.iso_week) if body.iso_year and body.iso_week else previous_iso_week(today_in_tz())
    try:
        date.fromisocalendar(year, week, 1)
    except ValueError as exc:
        raise HTTPException(422, "not a valid ISO week") from exc
    if body.force and user.role != "approver":
        raise HTTPException(403, "approver role required to force a new revision")
    job_id = enqueue(s, "weekly_loop", {"iso_year": year, "iso_week": week, "force": int(body.force)}, max_attempts=1)
    s.add(
        AuditLog(
            actor=user.email,
            entity="weekly_run",
            entity_id=job_id,
            action="triggered",
            meta={"iso_year": year, "iso_week": week, "force": body.force},
        )
    )
    s.commit()
    return {"job_id": job_id, "iso_year": year, "iso_week": week}


@router.post("/weekly-runs/upload", status_code=201)
async def upload(file: UploadFile, s: DB, user: User = Depends(require("support"))) -> dict[str, object]:
    """Reviews CSV -> redacted rows. Only redacted text reaches the database. (Starlette may spool a large upload to a
    temp file; it is deleted when the request ends.)"""
    import io

    raw = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "file too large")
    try:
        up_id = ingest.import_csv(s, io.BytesIO(raw), user.email)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    up = s.get(ReviewUpload, up_id)
    assert up is not None
    up.filename = (file.filename or "upload.csv")[:120]
    s.add(AuditLog(actor=user.email, entity="review_upload", entity_id=up_id, action="uploaded"))
    s.commit()
    return {
        "upload_id": up_id,
        "rows_total": up.rows_total,
        "rows_kept": up.rows_kept,
        "rows_dropped_pii": up.rows_dropped_pii,
        "rows_duplicate": up.rows_duplicate,
    }


def _run_row(r: WeeklyRun) -> dict[str, object]:
    return {
        "id": r.id,
        "iso_year": r.iso_year,
        "iso_week": r.iso_week,
        "revision": r.revision,
        "status": r.status,
        "step": r.step,
        "attention_reason": r.attention_reason,
        "stats": r.stats,
    }


@router.get("/weekly-runs/review-weeks")
def review_weeks(s: DB, _u: User = Depends(require("support"))) -> list[dict[str, int]]:
    """ISO weeks that have at least one stored review, newest first, so the UI can default to a week with data."""
    per_week: dict[tuple[int, int], int] = {}
    for d, n in s.execute(select(Review.review_date, func.count()).group_by(Review.review_date)):
        iso = d.isocalendar()
        per_week[(iso[0], iso[1])] = per_week.get((iso[0], iso[1]), 0) + int(n)
    return [{"iso_year": y, "iso_week": w, "reviews": n} for (y, w), n in sorted(per_week.items(), reverse=True)]


@router.get("/weekly-runs")
def list_runs(s: DB, _u: User = Depends(require("support"))) -> list[dict[str, object]]:
    return [_run_row(r) for r in s.scalars(select(WeeklyRun).order_by(WeeklyRun.id.desc()).limit(50))]


@router.get("/weekly-runs/{run_id}")
def run_detail(run_id: int, s: DB, _u: User = Depends(require("support"))) -> dict[str, object]:
    run = s.get(WeeklyRun, run_id)
    if run is None:
        raise HTTPException(404, "run not found")
    themes = s.scalars(select(Theme).where(Theme.weekly_run_id == run_id).order_by(Theme.rank)).all()
    conf = s.scalars(select(Confusion).where(Confusion.weekly_run_id == run_id)).first()
    pulse = s.scalars(select(Pulse).where(Pulse.weekly_run_id == run_id)).first()
    ex = s.scalars(select(Explainer).where(Explainer.weekly_run_id == run_id)).first()
    quotes = []
    if pulse:
        for q in s.scalars(select(PulseQuote).where(PulseQuote.pulse_id == pulse.id).order_by(PulseQuote.position)):
            rv = s.get(Review, q.review_id)
            quotes.append(
                {"review_id": q.review_id, "text": rv.text if rv else None, "rating": rv.rating if rv else None}
            )
    acts = s.scalars(
        select(PendingAction).where(PendingAction.weekly_run_id == run_id).order_by(PendingAction.id)
    ).all()
    return {
        **_run_row(run),
        "themes": [{"id": t.id, "label": t.label, "description": t.description, "review_count": t.review_count, "rank": t.rank, "is_top3": t.is_top3} for t in themes],
        "confusion": {"statement": conf.statement, "theme_id": conf.theme_id, "evidence_review_ids": conf.evidence_review_ids} if conf else None,
        "pulse": {"id": pulse.id, "body": pulse.body, "word_count": pulse.word_count, "actions": pulse.actions, "status": pulse.status, "quotes": quotes} if pulse else None,
        "explainer": {"id": ex.id, "code": ex.code, "title": ex.title, "bullets": ex.bullets, "links": ex.links, "status": ex.status} if ex else None,
        "actions": [{"id": a.id, "type": a.type, "status": a.status} for a in acts],
        "repeated_questions": [
            {"cluster_id": r["cluster_id"], "canonical_text": r["text"], "count": r["n"]} for r in (run.stats or {}).get("repeated", [])
        ],
    }  # fmt: skip


@router.get("/themes/{theme_id}/reviews")
def theme_reviews(
    theme_id: int, s: DB, limit: int = 50, offset: int = 0, _u: User = Depends(require("support"))
) -> dict[str, object]:
    """The traceability view: every theme links to the reviews it was built from."""
    if s.get(Theme, theme_id) is None:
        raise HTTPException(404, "theme not found")
    limit = max(1, min(limit, 200))
    total = s.scalar(select(func.count()).select_from(ThemeReview).where(ThemeReview.theme_id == theme_id))
    rows = s.execute(
        select(Review, ThemeReview.distance).join(ThemeReview, ThemeReview.review_id == Review.id)
        .where(ThemeReview.theme_id == theme_id).order_by(ThemeReview.distance).limit(limit).offset(max(0, offset))
    ).all()  # fmt: skip
    return {
        "total": total,
        "reviews": [
            {
                "id": r.id,
                "date": r.review_date,
                "rating": r.rating,
                "text": r.text,
                "distance": round(float(d or 0.0), 4),
            }
            for r, d in rows
        ],
    }
