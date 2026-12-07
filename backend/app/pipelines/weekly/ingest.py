"""CSV -> redacted `reviews` (impl 10.2). Raw text is never stored: only redact()'s output reaches the database.

Required columns: review_id, date, rating, text (extra columns such as iso_week/app_version are ignored).
"""

import re
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Review, ReviewUpload
from app.privacy import redact
from app.retrieval import embed

REQUIRED = {"review_id", "date", "rating", "text"}
_TOKEN = re.compile(r"\[REDACTED_[A-Z]+\]")


def _mostly_pii(redacted: str) -> bool:
    """More than half of the tokens were redacted: nothing useful is left."""
    words = redacted.split()
    return bool(words) and len(_TOKEN.findall(redacted)) / len(words) > 0.5


def _parse_date(value: str) -> date:
    return datetime.strptime(value.strip()[:10], "%Y-%m-%d").date()


def week_bounds(iso_year: int, iso_week: int) -> tuple[date, date]:
    start = date.fromisocalendar(iso_year, iso_week, 1)
    return start, start + timedelta(days=6)


def import_csv(session: Session, path_or_file: Any, uploaded_by: str) -> int:
    df = pd.read_csv(path_or_file, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    missing = REQUIRED - set(df.columns)
    if missing:
        raise ValueError(f"missing columns: {sorted(missing)}")
    name = Path(path_or_file).name if isinstance(path_or_file, str | Path) else "upload.csv"
    up = ReviewUpload(filename=name, uploaded_by=uploaded_by)
    session.add(up)
    session.flush()
    known = set(session.scalars(select(Review.external_review_id)))
    stats: Counter[str] = Counter()
    for row in df.itertuples(index=False):
        stats["total"] += 1
        text = str(row.text).strip()
        rid = str(row.review_id).strip()
        if not text or not rid:
            stats["dropped_empty"] += 1
            continue
        r = redact(text)
        if r.had_pii and _mostly_pii(r.text):
            stats["dropped_pii"] += 1
            continue
        if rid in known:
            stats["duplicate"] += 1
            continue
        try:
            rating = int(float(row.rating or 0)) or None
            day = _parse_date(str(row.date))
        except ValueError:
            stats["dropped_malformed"] += 1
            continue
        known.add(rid)
        session.add(
            Review(
                upload_id=up.id, external_review_id=rid, review_date=day, rating=rating, text=r.text, had_pii=r.had_pii
            )
        )
        stats["kept"] += 1
    up.rows_total, up.rows_kept = stats["total"], stats["kept"]
    up.rows_dropped_pii, up.rows_duplicate = stats["dropped_pii"], stats["duplicate"]
    session.flush()
    return up.id


def reviews_for_week(session: Session, iso_year: int, iso_week: int) -> list[Review]:
    start, end = week_bounds(iso_year, iso_week)  # original Play Store dates; nothing is shifted (R10, R16)
    return list(
        session.scalars(
            select(Review).where(Review.review_date >= start, Review.review_date <= end).order_by(Review.id)
        )
    )


def fill_embeddings(session: Session, reviews: list[Review], batch: int = 128) -> int:
    todo = [r for r in reviews if r.embedding is None]
    for i in range(0, len(todo), batch):
        chunk = todo[i : i + batch]
        for r, v in zip(chunk, embed.embed_passages([str(r.text) for r in chunk]), strict=True):
            r.embedding = v
    session.flush()
    return len(todo)
