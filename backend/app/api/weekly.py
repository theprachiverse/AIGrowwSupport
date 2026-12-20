from datetime import date, timedelta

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
from app.pipelines.weekly import compare as wow
from app.pipelines.weekly import ingest
from app.pipelines.weekly.cluster import PRAISE_MEAN_RATING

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


@router.get("/weekly-runs/overview")
def overview(s: DB, weeks: int = 8, _u: User = Depends(require("support"))) -> list[dict[str, object]]:
    """One row per analysed week, oldest first, for the chart at the top of the Weekly Pulse page. Only finished runs (newest
    revision of each week) and only what is stored: how many reviews were themed, how many of them sit in themes that are
    not praise, the average star rating of the themed reviews, and the biggest issue. Nothing is estimated."""
    weeks = max(1, min(weeks, 26))
    newest: dict[tuple[int, int], WeeklyRun] = {}
    for r in s.scalars(select(WeeklyRun).where(WeeklyRun.status.in_(FINISHED)).order_by(WeeklyRun.revision)):
        newest[(r.iso_year, r.iso_week)] = r
    picked = [newest[k] for k in sorted(newest)[-weeks:]]
    if not picked:
        return []
    ids = [r.id for r in picked]
    themes = s.scalars(select(Theme).where(Theme.weekly_run_id.in_(ids))).all()
    stats = {
        tid: (float(total or 0), int(n or 0))
        for tid, total, n in s.execute(
            select(ThemeReview.theme_id, func.sum(Review.rating), func.count(Review.rating))
            .join(Review, Review.id == ThemeReview.review_id)
            .where(ThemeReview.theme_id.in_([t.id for t in themes]))
            .group_by(ThemeReview.theme_id)
        )
    }
    by_run: dict[int, list[Theme]] = {}
    for t in themes:
        by_run.setdefault(t.weekly_run_id, []).append(t)
    out: list[dict[str, object]] = []
    for r in picked:
        mine = by_run.get(r.id, [])
        total = sum(t.review_count for t in mine)
        issues = [
            t for t in mine if stats.get(t.id, (0.0, 0))[1] and stats[t.id][0] / stats[t.id][1] <= PRAISE_MEAN_RATING
        ]
        rated = sum(stats.get(t.id, (0.0, 0))[1] for t in mine)
        star_sum = sum(stats.get(t.id, (0.0, 0))[0] for t in mine)
        top = max(issues, key=lambda t: t.review_count, default=None)
        out.append(
            {
                "run_id": r.id, "iso_year": r.iso_year, "iso_week": r.iso_week, "revision": r.revision,
                "themed_reviews": total,
                "issue_reviews": sum(t.review_count for t in issues),
                "issue_share": round(100.0 * sum(t.review_count for t in issues) / total, 1) if total else None,
                "avg_rating": round(star_sum / rated, 2) if rated else None,
                "top_issue": top.label if top else None,
                "top_issue_reviews": top.review_count if top else None,
            }
        )  # fmt: skip
    return out


FINISHED = ("awaiting_approval", "completed")  # the themes are saved, labelled and ranked
MAX_COMPARE_WEEKS = 12


def _week_key(r: WeeklyRun) -> tuple[int, int]:
    return (r.iso_year, r.iso_week)


def _theme_vectors(rows: list[Theme]) -> list[tuple[float, ...] | None]:
    """Embeddings of "label. description", so differently worded names of one topic can be matched. If the embedder is not
    available the comparison still works on exact names and says so."""
    try:
        from app.retrieval import embed

        vecs = embed.embed_passages([f"{t.label}. {t.description or ''}".strip() for t in rows])
        return [tuple(float(x) for x in v) for v in vecs]
    except Exception:  # noqa: BLE001 - never let the optional matching break the page
        return [None] * len(rows)


@router.get("/weekly-runs/{run_id}/compare")
def compare_weeks(
    run_id: int,
    s: DB,
    prev_year: int | None = None,
    prev_week: int | None = None,
    _u: User = Depends(require("support")),
) -> dict[str, object]:
    """What changed against another week, from the two stored runs. No model call, nothing is run or written.
    `prev_year` and `prev_week` pick the week; without them the last analysed week before this one is used."""
    cur = s.get(WeeklyRun, run_id)
    if cur is None:
        raise HTTPException(404, "run not found")
    if (prev_year is None) != (prev_week is None):
        raise HTTPException(422, "give both prev_year and prev_week, or neither")
    here = _week_key(cur)
    latest: dict[tuple[int, int], WeeklyRun] = {}  # newest revision of each week, any status
    finished: dict[tuple[int, int], WeeklyRun] = {}  # newest finished revision of each week
    for r in s.scalars(select(WeeklyRun).order_by(WeeklyRun.revision)):
        latest[_week_key(r)] = r
        if r.status in FINISHED:
            finished[_week_key(r)] = r
    stored: dict[tuple[int, int], int] = {}
    for d, n in s.execute(select(Review.review_date, func.count()).group_by(Review.review_date)):
        iso = d.isocalendar()
        stored[(iso[0], iso[1])] = stored.get((iso[0], iso[1]), 0) + int(n)

    def state_of(k: tuple[int, int]) -> str:
        if k in finished:
            return "analysed"
        if k in latest:
            return "running" if latest[k].status not in ("failed", "needs_attention") else "not_finished"
        return "reviews_only" if stored.get(k) else "no_data"

    # the weeks the picker offers: before this one, back to the earliest week with any data, at most 12
    known = set(latest) | set(stored)
    options: list[dict[str, object]] = []
    day = date.fromisocalendar(*here, 1) - timedelta(weeks=1)
    earliest = min((k for k in known if k < here), default=None)
    while earliest is not None and len(options) < MAX_COMPARE_WEEKS:
        k = (day.isocalendar()[0], day.isocalendar()[1])
        if k < earliest:
            break
        options.append({"iso_year": k[0], "iso_week": k[1], "state": state_of(k), "reviews": stored.get(k, 0)})
        day -= timedelta(weeks=1)

    out: dict[str, object] = {"iso_year": here[0], "iso_week": here[1], "options": options}
    if cur.status not in FINISHED:
        return {**out, "state": "current_not_ready"}
    if prev_year is not None and prev_week is not None:
        try:
            date.fromisocalendar(prev_year, prev_week, 1)
        except ValueError as exc:
            raise HTTPException(422, "not a valid ISO week") from exc
        pk = (prev_year, prev_week)
        if pk >= here:
            return {**out, "state": "not_before"}
    else:
        auto = max((k for k in finished if k < here), default=None)
        if auto is None:
            return {**out, "state": "no_previous"}
        pk = auto
    other = finished.get(pk)
    if other is None:
        bad = latest.get(pk)
        return {
            **out,
            "state": state_of(pk),
            "prev": {"iso_year": pk[0], "iso_week": pk[1]},
            "reviews_stored": stored.get(pk, 0),
            "reason": bad.attention_reason if bad else None,
        }
    cur_t = list(s.scalars(select(Theme).where(Theme.weekly_run_id == cur.id).order_by(Theme.rank)))
    prev_t = list(s.scalars(select(Theme).where(Theme.weekly_run_id == other.id).order_by(Theme.rank)))
    if not cur_t or not prev_t:
        return {**out, "state": "no_theme_data", "prev": {"iso_year": pk[0], "iso_week": pk[1]}}
    cv, pv = _theme_vectors(cur_t), _theme_vectors(prev_t)
    comp = wow.compare(
        [wow.ThemeIn(t.label, t.review_count, v) for t, v in zip(cur_t, cv, strict=True)],
        [wow.ThemeIn(t.label, t.review_count, v) for t, v in zip(prev_t, pv, strict=True)],
    )
    skipped = [{"iso_year": k[0], "iso_week": k[1]} for k in sorted(known) if pk < k < here and k not in finished]
    return {
        **out,
        "state": "ok",
        "auto": prev_year is None,
        "prev": {"iso_year": pk[0], "iso_week": pk[1], "run_id": other.id},
        "skipped_weeks": skipped,
        "total": comp.total,
        "prev_total": comp.prev_total,
        "low_volume": comp.low_volume,
        "matching_limited": any(v is None for v in cv + pv),
        "rows": [{**r.__dict__, "sentence": wow.sentence(r)} for r in comp.rows],
        "biggest": comp.biggest.__dict__ | {"sentence": wow.sentence(comp.biggest)} if comp.biggest else None,
        "not_matched_last_week": comp.not_matched_last_week,
    }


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
