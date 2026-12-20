"""Weekly loop: CSV -> themes -> confusion -> pulse + canonical explainer -> `awaiting_approval` (impl 10, PS 4.1).

A step runner with persisted progress: `weekly_runs.step` is the last completed step, so a crashed run resumes after
it. Each step first deletes the rows it (and every later step) owns for this run, so a re-run never duplicates.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy import delete, func, select, update
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Session, sessionmaker

from app.agents.weekly import explainer as explainer_agent
from app.agents.weekly import steps as llm_steps
from app.approvals.actions import create_actions_for_run
from app.db.base import make_session_factory
from app.db.models import (
    AuditLog,
    CanonicalChunk,
    Confusion,
    Explainer,
    PendingAction,
    Pulse,
    PulseQuote,
    PulseRepeatedQuestion,
    Review,
    ReviewUpload,
    Theme,
    ThemeReview,
    WeeklyRun,
)
from app.jobs.handlers import register
from app.llm.client import LLMRefusal
from app.llm.providers import ProviderUnavailable
from app.pipelines import connect
from app.pipelines.weekly import ingest
from app.pipelines.weekly.cluster import PRAISE_MEAN_RATING, cluster_reviews, is_substantive, rank_score
from app.privacy.types import PIILeakError, assert_clean
from app.retrieval import embed
from app.retrieval.persist import ensure_chunk, vector_of
from app.retrieval.sources import Allowlist
from app.scope.validators import output_banned
from app.settings import settings

log = logging.getLogger("weekly_loop")

STEPS = [
    "ingest",
    "cluster",
    "label",
    "rank",
    "confusion",
    "repeated_questions",
    "explainer",  # before the pulse: the pulse's confusion line must describe the confusion the explainer answers
    "pulse",
    "validate",
    "create_actions",
]
STATUS_FOR_STEP = {
    "ingest": "ingesting", "cluster": "clustering", "label": "clustering", "rank": "clustering",
    "confusion": "generating", "repeated_questions": "generating", "pulse": "generating", "explainer": "generating",
    "validate": "validating", "create_actions": "validating",
}  # fmt: skip
MAX_WORDS, MAX_PULSE_ATTEMPTS = 250, 3
MAX_CONFUSION_TRIES = (
    3  # distinct confusions tried before the run stops for a human (the corpus may not cover the first)
)
CONFUSION_REVIEWS_PER_THEME, LABEL_REVIEWS = 25, 20


class NeedsAttention(Exception):
    """The run cannot continue without a human (no data, a generator that keeps failing its checks)."""


@dataclass
class Ctx:
    factory: sessionmaker[Session]
    store: Any
    allowlist: Allowlist
    run_id: int
    iso_year: int
    iso_week: int


# ---------- helpers ----------
def week_range(iso_year: int, iso_week: int) -> str:
    a, b = ingest.week_bounds(iso_year, iso_week)
    return f"{a:%d %b} – {b:%d %b %Y}"


def word_count(body: str) -> int:
    return len(body.split())


def _purge_from(s: Session, run_id: int, step: str) -> None:
    """Delete everything owned by `step` and the steps after it (idempotent re-runs)."""
    later = set(STEPS[STEPS.index(step) :])
    if "create_actions" in later:
        s.execute(delete(PendingAction).where(PendingAction.weekly_run_id == run_id))
    pulse_ids = list(s.scalars(select(Pulse.id).where(Pulse.weekly_run_id == run_id)))
    if "explainer" in later:
        ex_ids = list(s.scalars(select(Explainer.id).where(Explainer.weekly_run_id == run_id)))
        if ex_ids:
            s.execute(delete(CanonicalChunk).where(CanonicalChunk.explainer_id.in_(ex_ids)))
            s.execute(delete(Explainer).where(Explainer.id.in_(ex_ids)))
    if "pulse" in later and pulse_ids:
        s.execute(delete(PulseQuote).where(PulseQuote.pulse_id.in_(pulse_ids)))
        s.execute(delete(PulseRepeatedQuestion).where(PulseRepeatedQuestion.pulse_id.in_(pulse_ids)))
        s.execute(delete(Pulse).where(Pulse.id.in_(pulse_ids)))
    if "confusion" in later:
        s.execute(delete(Confusion).where(Confusion.weekly_run_id == run_id))
    if "cluster" in later:
        theme_ids = list(s.scalars(select(Theme.id).where(Theme.weekly_run_id == run_id)))
        if theme_ids:
            s.execute(delete(ThemeReview).where(ThemeReview.theme_id.in_(theme_ids)))
            s.execute(delete(Theme).where(Theme.id.in_(theme_ids)))


def _substantive_reviews(s: Session, ctx: Ctx) -> list[Review]:
    return [r for r in ingest.reviews_for_week(s, ctx.iso_year, ctx.iso_week) if is_substantive(str(r.text))]


def _fetch_from_play_store(s: Session, ctx: Ctx) -> None:
    """Read this ISO week from the public Play Store page (English, emoji-free, PII redacted) and store it."""
    import csv
    import io

    from app.scripts.collect_reviews import collect

    start = date.fromisocalendar(ctx.iso_year, ctx.iso_week, 1)
    try:
        rows, _stats = collect(start, start + timedelta(days=6))
    except Exception as exc:  # noqa: BLE001 - network, rate limit or a changed page: say so instead of failing the run
        raise NeedsAttention(f"could not read the Play Store for {ctx.iso_year}-W{ctx.iso_week:02d}: {exc}") from exc
    if not rows:
        return
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["review_id", "date", "iso_week", "rating", "text", "app_version"])
    w.writeheader()
    w.writerows(rows)
    buf.seek(0)
    up_id = ingest.import_csv(s, buf, "play-store")
    s.get(ReviewUpload, up_id).filename = f"playstore:{ctx.iso_year}-W{ctx.iso_week:02d}"  # type: ignore[union-attr]
    s.flush()


# ---------- steps ----------
def step_ingest(s: Session, ctx: Ctx, run: WeeklyRun) -> None:
    path = Path(settings.reviews_csv_path)
    if path.exists():
        mtime = datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat()
        marker = f"{path.name}@{mtime}"
        if s.scalar(select(func.count()).select_from(ReviewUpload).where(ReviewUpload.filename == marker)) == 0:
            up_id = ingest.import_csv(s, path, "scheduler")
            s.get(ReviewUpload, up_id).filename = marker  # type: ignore[union-attr]  # re-import only when the file changes
    week = ingest.reviews_for_week(s, ctx.iso_year, ctx.iso_week)
    if not week and settings.play_store_fetch:
        _fetch_from_play_store(s, ctx)
        week = ingest.reviews_for_week(s, ctx.iso_year, ctx.iso_week)
    if not week:
        raise NeedsAttention(f"no reviews for ISO week {ctx.iso_year}-W{ctx.iso_week:02d}")
    subst = [r for r in week if is_substantive(str(r.text))]
    if not subst:
        raise NeedsAttention("no review has at least 4 words")
    ingest.fill_embeddings(s, subst)
    run.stats = {
        "reviews": len(week),
        "clustered": len(subst),
        "short_excluded": len(week) - len(subst),
        # short reviews are mostly 5-star praise (87% on 12 real weeks), but a quarter of all low-rated reviews are short
        # ("fraud", "slow"): they cannot be themed, so at least count them instead of dropping them silently
        "short_low_rated": sum(
            1 for r in week if not is_substantive(str(r.text)) and r.rating is not None and r.rating <= 3
        ),
        "low_volume": len(subst) < 20,
    }


def step_cluster(s: Session, ctx: Ctx, run: WeeklyRun) -> None:
    rows = _substantive_reviews(s, ctx)
    X = np.asarray([r.embedding for r in rows], dtype=np.float32)
    themes = cluster_reviews(X, [str(r.text) for r in rows], [r.rating for r in rows])
    stats = dict(run.stats)
    stats["terms"] = {}
    stats["themes"] = len(themes)
    made: list[tuple[Theme, float]] = []
    for i, t in enumerate(themes, 1):
        th = Theme(
            weekly_run_id=ctx.run_id,
            label=f"Theme {i}",
            review_count=len(t.members),
            rank=i,
            is_top3=i <= 3,
            centroid=t.centroid.tolist(),
        )
        s.add(th)
        s.flush()
        stats["terms"][str(th.id)] = t.top_terms
        for m, d in zip(t.members, t.distances, strict=True):
            s.add(ThemeReview(theme_id=th.id, review_id=rows[m].id, distance=d))
        made.append((th, _mean_rating_of([rows[m].rating for m in t.members])))
    stats.update(_count_short_reviews(s, ctx, made))
    run.stats = stats


SHORT_PRAISE_MIN_RATING = 4
SHORT_DISTANCE = 2.0  # the largest cosine distance: a short review sorts after every real member of its theme


def _mean_rating_of(ratings: list[int | None]) -> float:
    rs = [float(r) for r in ratings if r]
    return sum(rs) / len(rs) if rs else 3.0


def _count_short_reviews(s: Session, ctx: Ctx, made: list[tuple[Theme, float]]) -> dict[str, int]:
    """Account for the reviews under 4 words instead of dropping them.

    Measured on a real week: 97% of them are 4-5 star praise ("good app", "nice") and the few low-rated ones ("slow",
    "worst") sit too close to every theme in embedding space to be placed reliably. So short reviews rated 4-5 are
    counted in the praise theme (the one with the highest mean rating, if that is at least 4); short reviews rated 1-3
    stay unthemed and are reported separately. Short reviews never reach a prompt: `_theme_reviews` skips them."""
    short = [r for r in ingest.reviews_for_week(s, ctx.iso_year, ctx.iso_week) if not is_substantive(str(r.text))]
    praise = [r for r in short if (r.rating or 0) >= SHORT_PRAISE_MIN_RATING]
    best = max(made, key=lambda m: m[1], default=None)
    counted = 0
    if best is not None and best[1] >= SHORT_PRAISE_MIN_RATING and praise:
        for r in praise:
            s.add(ThemeReview(theme_id=best[0].id, review_id=r.id, distance=SHORT_DISTANCE))
        best[0].review_count += len(praise)
        counted = len(praise)
    s.flush()
    return {
        "short_praise": counted,
        "short_excluded": len(short) - counted,
        "reviews_analysed": sum(t.review_count for t, _ in made),
    }


def _theme_reviews(s: Session, theme_id: int, limit: int) -> list[tuple[int, str]]:
    q = (
        select(Review.id, Review.text)
        .join(ThemeReview, ThemeReview.review_id == Review.id)
        .where(ThemeReview.theme_id == theme_id)
        .order_by(ThemeReview.distance)
        .limit(limit * 2)  # short reviews (counted in the praise theme) sort last; they never reach a prompt
    )
    return [(int(i), str(t)) for i, t in s.execute(q) if is_substantive(str(t))][:limit]


MERGE_MAX_MEAN_RATING = 3.5  # only complaint themes merge; praise is never folded into a complaint
NO_MERGE_CATEGORIES = {"other"}  # "other" is a catch-all, not a topic


def merge_same_category(s: Session, ctx: Ctx, run: WeeklyRun, categories: dict[int, str]) -> int:
    """Fold complaint themes the labeller put in the SAME category into the largest one; returns how many were folded.

    Found live: k-means splits one complaint topic in two ("Brokerage and Fees" / "High Charges & Fees", "App Performance
    Issues" / "App performance issues (2)") and two of the three top slots then say the same thing. Embedding similarity
    cannot tell these from truly distinct pairs (customer service vs trading scored higher), the category can."""
    themes = {t.id: t for t in s.scalars(select(Theme).where(Theme.weekly_run_id == ctx.run_id))}
    mean = {
        tid: float(s.scalar(select(func.avg(Review.rating)).join(ThemeReview, ThemeReview.review_id == Review.id).where(ThemeReview.theme_id == tid)) or 3.0)
        for tid in themes
    }  # fmt: skip
    by_cat: dict[str, list[int]] = {}
    for tid, cat in categories.items():
        if tid in themes and cat not in NO_MERGE_CATEGORIES and mean[tid] <= MERGE_MAX_MEAN_RATING:
            by_cat.setdefault(cat, []).append(tid)
    folded = 0
    stats = dict(run.stats)
    terms = dict(stats.get("terms", {}))
    for ids in by_cat.values():
        if len(ids) < 2:
            continue
        keep = max(ids, key=lambda i: themes[i].review_count)
        for gone in (i for i in ids if i != keep):
            s.execute(update(ThemeReview).where(ThemeReview.theme_id == gone).values(theme_id=keep))
            themes[keep].review_count += themes[gone].review_count
            terms[str(keep)] = list(dict.fromkeys(terms.get(str(keep), []) + terms.pop(str(gone), [])))[:6]
            s.flush()
            s.delete(themes[gone])
            folded += 1
        members = s.execute(
            select(ThemeReview, Review.embedding)
            .join(Review, Review.id == ThemeReview.review_id)
            .where(ThemeReview.theme_id == keep)
        ).all()
        X = np.asarray([e for _, e in members], dtype=np.float32)
        X /= np.linalg.norm(X, axis=1, keepdims=True) + 1e-9
        centroid = X.mean(axis=0)
        centroid /= np.linalg.norm(centroid) + 1e-9
        themes[keep].centroid = centroid.tolist()
        for (tr, _), x in zip(members, X, strict=True):
            tr.distance = float(1 - x @ centroid)
    if folded:
        stats["terms"], stats["themes"] = terms, len(themes) - folded
        run.stats = stats
    return folded


def step_label(s: Session, ctx: Ctx, run: WeeklyRun) -> None:
    used: set[str] = set()
    categories: dict[int, str] = {}
    for n, th in enumerate(
        list(s.scalars(select(Theme).where(Theme.weekly_run_id == ctx.run_id).order_by(Theme.rank))), 1
    ):
        out = llm_steps.label_theme(
            run_id=ctx.run_id, theme_no=n, rows=_theme_reviews(s, th.id, LABEL_REVIEWS),
            terms=run.stats.get("terms", {}).get(str(th.id), []), session=s,
        )  # fmt: skip
        name, k = out.display_name.strip() or out.label, 2
        while name.lower() in used:  # display names must be unique across themes
            name, k = f"{out.display_name.strip()} ({k})", k + 1
        used.add(name.lower())
        categories[th.id] = out.label
        th.label, th.description = (
            assert_clean(name, what="theme label")[:80],
            assert_clean(out.description, what="theme description"),
        )
    merge_same_category(s, ctx, run, categories)


def step_rank(s: Session, ctx: Ctx, run: WeeklyRun) -> None:
    themes = list(s.scalars(select(Theme).where(Theme.weekly_run_id == ctx.run_id)))
    mean = {
        t.id: float(s.scalar(select(func.avg(Review.rating)).join(ThemeReview, ThemeReview.review_id == Review.id).where(ThemeReview.theme_id == t.id)) or 3.0)
        for t in themes
    }  # fmt: skip
    # same order as the clustering step: complaint themes first, praise only after them (see cluster.PRAISE_MEAN_RATING)
    order = sorted(themes, key=lambda t: (mean[t.id] > PRAISE_MEAN_RATING, -rank_score(t.review_count, mean[t.id])))
    for i, t in enumerate(order, 1):
        t.rank, t.is_top3 = i, i <= 3


def _top3(s: Session, ctx: Ctx) -> list[Theme]:
    return list(s.scalars(select(Theme).where(Theme.weekly_run_id == ctx.run_id, Theme.is_top3).order_by(Theme.rank)))


def _find_confusion(s: Session, ctx: Ctx, exclude: list[str] | None = None) -> llm_steps.ConfusionOut:
    top = _top3(s, ctx)
    return llm_steps.find_confusion(
        run_id=ctx.run_id, themes={t.id: _theme_reviews(s, t.id, CONFUSION_REVIEWS_PER_THEME) for t in top},
        names={t.id: str(t.label) for t in top}, session=s, exclude=exclude or [],
    )  # fmt: skip


def step_confusion(s: Session, ctx: Ctx, run: WeeklyRun) -> None:
    out = _find_confusion(s, ctx)
    s.add(Confusion(weekly_run_id=ctx.run_id, theme_id=out.theme_id, statement=assert_clean(out.statement, what="confusion"),
                    evidence_review_ids=sorted(set(out.evidence_review_ids))))  # fmt: skip


def step_repeated(s: Session, ctx: Ctx, run: WeeklyRun) -> None:
    rep = connect.repeated_questions(s, ctx.iso_year, ctx.iso_week)
    run.stats = {
        **run.stats,
        "repeated": [{"cluster_id": r.cluster_id, "n": r.n, "text": r.canonical_text} for r in rep],
    }


def quote_candidates(s: Session, ctx: Ctx, top: list[Theme]) -> dict[int, tuple[int, str]]:
    """R6: no PII, no [REDACTED_ token, 8-40 words, nearest the centroid, 6 per theme. id -> (theme_id, text)."""
    out: dict[int, tuple[int, str]] = {}
    for t in top:
        got = 0
        q = (
            select(Review.id, Review.text, Review.had_pii)
            .join(ThemeReview, ThemeReview.review_id == Review.id)
            .where(ThemeReview.theme_id == t.id)
            .order_by(ThemeReview.distance)
        )
        for rid, text, had_pii in s.execute(q):
            n = len(str(text).split())
            if had_pii or "[REDACTED_" in str(text) or not 8 <= n <= 40:
                continue
            out[int(rid)] = (t.id, str(text))
            got += 1
            if got == 6:
                break
    return out


def render_pulse(
    run: WeeklyRun,
    top: list[Theme],
    lines: list[str],
    confusion_line: str,
    quotes: list[str],
    repeated: list[dict[str, Any]],
    actions: list[str],
) -> str:
    st = run.stats
    low = " · low review volume" if st.get("low_volume") else ""
    short_low = f", {st['short_low_rated']} of them rated 1-3 stars" if st.get("short_low_rated") else ""
    counted = f"{st['short_praise']} short praise counted in the praise theme, " if st.get("short_praise") else ""
    out = [
        f"Groww Weekly Product Pulse: Week {run.iso_week}, {week_range(run.iso_year, run.iso_week)}",
        f"Reviews analysed: {st['reviews']} ({counted}{st['short_excluded']} too short to theme{short_low}) · Themes: {st.get('themes', len(top))}{low}", "", "Top themes",
    ]  # fmt: skip
    out += [
        f"{i}. {t.label} ({t.review_count} reviews): {line}"
        for i, (t, line) in enumerate(zip(top, lines, strict=False), 1)
    ]
    out += ["", f"Recurring confusion: {confusion_line}", "", "What users said"] + [f'• "{q}"' for q in quotes]
    if repeated:
        out += ["", "Repeated support questions (≥5 this week)"] + [
            f'• "{r["text"]}" ({r["n"]}×)' for r in repeated[:3]
        ]
    out += ["", "Action ideas"] + [f"{i}. {a}" for i, a in enumerate(actions, 1)]
    return "\n".join(out)


THEME_LINE_MARGIN = 0.03


def misaligned_theme_lines(top: list[Theme], lines: list[str]) -> list[int]:
    """1-based numbers of theme lines that read closer to ANOTHER top theme than to their own. Found live: the pulse
    writer returned lines in the wrong order ("Hidden Charges: users praise the app interface"). Near-duplicate themes
    stay within the margin, so only a clear swap is rejected."""
    if len(top) < 2 or len(lines) != len(top):
        return []
    import numpy as np

    vecs = np.array(embed.embed_passages([f"{t.label}. {t.description or ''}" for t in top] + list(lines)))
    themes, texts = vecs[: len(top)], vecs[len(top) :]
    sims = texts @ themes.T / (np.linalg.norm(texts, axis=1)[:, None] * np.linalg.norm(themes, axis=1)[None, :])
    return [i + 1 for i in range(len(top)) if sims[i].max() - sims[i, i] > THEME_LINE_MARGIN]


def step_pulse(s: Session, ctx: Ctx, run: WeeklyRun) -> None:
    top = _top3(s, ctx)
    conf = s.scalars(select(Confusion).where(Confusion.weekly_run_id == ctx.run_id)).one()
    cands = quote_candidates(s, ctx, top)
    repeated = list(run.stats.get("repeated", []))
    summary = "\n".join(f"{i}. {t.label}: {t.description} ({t.review_count} reviews)" for i, t in enumerate(top, 1))
    feedback = ""
    for _ in range(MAX_PULSE_ATTEMPTS):
        parts = llm_steps.write_pulse_parts(
            run_id=ctx.run_id, summary=summary, confusion=str(conf.statement), repeated=[r["text"] for r in repeated[:3]],
            candidates={rid: txt for rid, (_t, txt) in cands.items()}, feedback=feedback, session=s,
        )  # fmt: skip
        ids = list(dict.fromkeys(parts.quote_review_ids))
        want_quotes = min(3, len(cands))
        if (
            len(ids) != want_quotes
            or not set(ids) <= set(cands)
            or len(parts.actions) != 3
            or len(parts.theme_lines) != len(top)
        ):
            feedback = f"\n\nYour previous answer was rejected: need exactly {len(top)} theme_lines, {want_quotes} distinct quote ids from the candidates and 3 actions."
            continue
        quotes = [cands[i][1] for i in ids]  # verbatim review text; the model only chose ids
        body = render_pulse(run, top, parts.theme_lines, parts.confusion_line, quotes, repeated, parts.actions)
        n = word_count(body)
        if n > MAX_WORDS:
            feedback = f"\n\nRendered pulse is {n} words; the limit is {MAX_WORDS}. Shorten theme_lines and actions."
            continue
        if output_banned(body):
            feedback = "\n\nYour previous answer used banned advice wording. Rewrite it as plain facts."
            continue
        if bad := misaligned_theme_lines(top, parts.theme_lines):
            feedback = (
                "\n\nYour previous answer was rejected: theme_lines must be in the same order as the numbered themes and "
                f"each line must describe ITS OWN theme. Lines {', '.join(map(str, bad))} describe a different theme."
            )
            continue
        pulse = Pulse(
            weekly_run_id=ctx.run_id,
            body=assert_clean(body, what="pulse"),
            word_count=n,
            actions=list(parts.actions),
            status="draft",
        )
        s.add(pulse)
        s.flush()
        for pos, rid in enumerate(ids, 1):
            s.add(PulseQuote(pulse_id=pulse.id, review_id=rid, position=pos))
        for r in repeated:
            s.add(PulseRepeatedQuestion(pulse_id=pulse.id, cluster_id=r["cluster_id"], count=r["n"]))
        return
    raise NeedsAttention(f"pulse did not pass its checks after {MAX_PULSE_ATTEMPTS} attempts")


def step_explainer(s: Session, ctx: Ctx, run: WeeklyRun) -> None:
    """Build the explainer for the week's confusion. The official corpus does not cover every complaint (it is mostly
    fund documents, so a gripe about the broker's own charges has no answer in it): when the documents do not answer the
    confusion, a different one is asked for, up to MAX_CONFUSION_TRIES, and the Confusion row becomes the one that was
    answered. Only when all of them fail does the run stop for a human."""
    conf = s.scalars(select(Confusion).where(Confusion.weekly_run_id == ctx.run_id)).one()
    tried: list[str] = []
    while True:
        try:
            draft, seen = explainer_agent.build_explainer(
                run_id=ctx.run_id, confusion=str(conf.statement), store=ctx.store, allowlist=ctx.allowlist, session=s
            )
            break
        except llm_steps.StepFailed as e:
            tried.append(str(conf.statement))
            if len(tried) >= MAX_CONFUSION_TRIES:
                raise NeedsAttention(f"{e} [{len(tried)} confusions tried]") from e
            try:
                alt = _find_confusion(s, ctx, exclude=tried)
            except llm_steps.StepFailed:
                raise NeedsAttention(f"{e} [{len(tried)} confusion tried]") from e
            conf.statement = assert_clean(alt.statement, what="confusion")
            conf.theme_id, conf.evidence_review_ids = alt.theme_id, sorted(set(alt.evidence_review_ids))
    if tried:
        run.stats = {**run.stats, "confusions_skipped": tried}
    bullets, links = [], []
    for b in draft.bullets:
        hit = seen[b.chunk_id]
        sid = ensure_chunk(s, hit, vector_of(ctx.store, hit))
        bullets.append({"text": b.text, "chunk_id": b.chunk_id, "source_id": sid})
        if hit.url not in links:
            links.append(hit.url)
    code = f"CE-{ctx.iso_year}-W{ctx.iso_week:02d}-{run.revision:02d}"
    s.add(Explainer(code=code, weekly_run_id=ctx.run_id, confusion_id=conf.id, title=assert_clean(draft.title, what="explainer title"),
                    bullets=bullets, links=links[:2], status="draft"))  # fmt: skip


def validate_run(s: Session, ctx: Ctx) -> list[str]:
    """Independent of the generators: every weekly invariant re-checked from the stored rows."""
    problems: list[str] = []
    themes = list(s.scalars(select(Theme).where(Theme.weekly_run_id == ctx.run_id)))
    if not 1 <= len(themes) <= 5:
        problems.append("themes must be 1 to 5")
    if sum(t.is_top3 for t in themes) != min(3, len(themes)):
        problems.append("top 3 not marked")
    for t in themes:
        if not s.scalar(select(func.count()).select_from(ThemeReview).where(ThemeReview.theme_id == t.id)):
            problems.append("a theme has no reviews")
    pulse = s.scalars(select(Pulse).where(Pulse.weekly_run_id == ctx.run_id)).first()
    ex = s.scalars(select(Explainer).where(Explainer.weekly_run_id == ctx.run_id)).first()
    if pulse is None:
        problems.append("no pulse")
    else:
        if word_count(str(pulse.body)) > MAX_WORDS:
            problems.append("pulse over 250 words")
        qs = list(s.scalars(select(PulseQuote).where(PulseQuote.pulse_id == pulse.id)))
        want = min(3, len(quote_candidates(s, ctx, _top3(s, ctx))))
        if len(qs) != want:
            problems.append(f"pulse needs exactly {want} quotes")
        for q in qs:
            r = s.get(Review, q.review_id)
            if r is None or f'"{r.text}"' not in str(pulse.body):
                problems.append("a quote is not verbatim")
        if len(list(pulse.actions)) != 3:
            problems.append("pulse needs exactly 3 actions")
        if output_banned(str(pulse.body)):
            problems.append("banned phrase in pulse")
    if ex is None:
        problems.append("no explainer")
    else:
        if not 1 <= len(ex.bullets) <= 6:
            problems.append("explainer bullets must be 1 to 6")
        if len(set(ex.links)) < 2 and len({b["source_id"] for b in ex.bullets}) >= 2:
            problems.append("explainer needs 2 links")
        if len(ex.links) > 2 or any(not ctx.allowlist.is_allowed(u) for u in ex.links):
            problems.append("explainer links must be at most 2 and allowlisted")
        if len({b["source_id"] for b in ex.bullets}) < 2:
            problems.append("explainer must cite 2 official sources")
        for b in ex.bullets:
            if output_banned(b["text"]):
                problems.append("banned phrase in explainer")
    for text in ([str(pulse.body)] if pulse else []) + ([b["text"] for b in ex.bullets] if ex else []):
        try:
            assert_clean(text, what="weekly artifact")
        except PIILeakError:
            problems.append("PII in a weekly artifact")
    return problems


def step_validate(s: Session, ctx: Ctx, run: WeeklyRun) -> None:
    problems = validate_run(s, ctx)
    if problems:
        raise NeedsAttention("validation failed: " + "; ".join(sorted(set(problems))))


def step_create_actions(s: Session, ctx: Ctx, run: WeeklyRun) -> None:
    pulse = s.scalars(select(Pulse).where(Pulse.weekly_run_id == ctx.run_id)).one()
    ex = s.scalars(select(Explainer).where(Explainer.weekly_run_id == ctx.run_id)).one()
    create_actions_for_run(s, run, pulse, ex)
    pulse.status, ex.status = "pending_approval", "pending_approval"


STEP_FUNCS: dict[str, Callable[[Session, Ctx, WeeklyRun], None]] = {
    "ingest": step_ingest, "cluster": step_cluster, "label": step_label, "rank": step_rank, "confusion": step_confusion,
    "repeated_questions": step_repeated, "pulse": step_pulse, "explainer": step_explainer, "validate": step_validate,
    "create_actions": step_create_actions,
}  # fmt: skip


# ---------- runner ----------
def _run(s: Session, run_id: int) -> WeeklyRun:
    run = s.get(WeeklyRun, run_id)
    assert run is not None
    return run


def get_or_create_run(s: Session, iso_year: int, iso_week: int, force: bool) -> WeeklyRun:
    latest = s.scalars(
        select(WeeklyRun)
        .where(WeeklyRun.iso_year == iso_year, WeeklyRun.iso_week == iso_week)
        .order_by(WeeklyRun.revision.desc())
    ).first()
    if latest is None or force:
        run = WeeklyRun(
            iso_year=iso_year,
            iso_week=iso_week,
            revision=(latest.revision + 1) if latest else 1,
            status="scheduled",
            started_at=datetime.now(UTC),
        )
        s.add(run)
        s.flush()
        s.add(AuditLog(actor="system", entity="weekly_run", entity_id=run.id, action="created", to_status="scheduled"))
        return run
    return latest


def _run_weekly(
    iso_year: int, iso_week: int, *, force: bool, factory: sessionmaker[Session], store: Any, allowlist: Allowlist | None,
) -> int:  # fmt: skip
    if store is None or allowlist is None:
        from app.retrieval.runtime import get_allowlist, get_store

        store, allowlist = store or get_store(), allowlist or get_allowlist()
    with factory() as s, s.begin():
        run = get_or_create_run(s, iso_year, iso_week, force)
        run_id = run.id
        if not force and run.status in ("awaiting_approval", "completed"):
            return run_id  # nothing to do: the scheduler may fire twice
        start = STEPS.index(run.step) + 1 if run.step else 0
    ctx = Ctx(factory, store, allowlist, run_id, iso_year, iso_week)
    for name in STEPS[start:]:
        with factory() as s, s.begin():
            run = _run(s, run_id)
            run.status, run.attention_reason = STATUS_FOR_STEP[name], None
        try:
            with factory() as s, s.begin():
                run = _run(s, run_id)
                _purge_from(s, run_id, name)
                STEP_FUNCS[name](s, ctx, run)
                run.step = name
        except NeedsAttention as e:
            with factory() as s, s.begin():
                run = _run(s, run_id)
                run.status, run.attention_reason = "needs_attention", str(e)[:300]
                s.add(
                    AuditLog(
                        actor="system",
                        entity="weekly_run",
                        entity_id=run_id,
                        action="needs_attention",
                        meta={"step": name},
                    )
                )
            return run_id
        except LLMRefusal:
            with factory() as s, s.begin():
                run = _run(s, run_id)
                run.status, run.attention_reason = "needs_attention", f"model refused at step {name}"
            return run_id
        except ProviderUnavailable:
            # every model provider is rate limited or down (free-tier quotas): not a bug and not a failed week. The finished steps
            # are kept, so running the same week again resumes at this step.
            with factory() as s, s.begin():
                run = _run(s, run_id)
                run.status = "needs_attention"
                run.attention_reason = (
                    f"model providers are rate limited at step {name}; run this week again in a few minutes"
                )
            return run_id
        except Exception:
            with factory() as s, s.begin():
                run = _run(s, run_id)
                run.status, run.attention_reason = "failed", f"error in step {name}"
            raise
    with factory() as s, s.begin():
        run = _run(s, run_id)
        run.status, run.finished_at = "awaiting_approval", datetime.now(UTC)
        s.add(
            AuditLog(
                actor="system",
                entity="weekly_run",
                entity_id=run_id,
                action="awaiting_approval",
                to_status="awaiting_approval",
            )
        )
    return run_id


WEEK_LOCK_BASE = 7_000_000


def run_weekly(
    iso_year: int, iso_week: int, *, force: bool = False, factory: sessionmaker[Session] | None = None, store: Any = None, allowlist: Allowlist | None = None,
) -> int:  # fmt: skip
    """Run (or resume) one ISO week. On PostgreSQL a per-week advisory lock stops a manual trigger and the scheduled
    run from executing the same week at once; the second caller returns -1 and leaves the first to finish."""
    factory = factory or make_session_factory()
    bind = factory.kw.get("bind")
    lock = None
    key = WEEK_LOCK_BASE + iso_year * 100 + iso_week
    if bind is not None and bind.dialect.name == "postgresql":
        lock = bind.connect()
        if not lock.execute(sql_text("SELECT pg_try_advisory_lock(:k)"), {"k": key}).scalar():
            lock.rollback()
            lock.close()
            log.info("weekly run %s-W%02d is already running elsewhere", iso_year, iso_week)
            return -1
    try:
        return _run_weekly(iso_year, iso_week, force=force, factory=factory, store=store, allowlist=allowlist)
    finally:
        if lock is not None:
            # close() only returns the connection to the pool, where a session-level advisory lock would stay held and make
            # every later run of this week look "already running": release it explicitly
            lock.execute(sql_text("SELECT pg_advisory_unlock(:k)"), {"k": key})
            lock.commit()
            lock.close()


register("weekly_loop")(
    lambda iso_year, iso_week, force=0: run_weekly(int(iso_year), int(iso_week), force=bool(int(force)))
)


def last_completed_week(today: date) -> tuple[int, int]:
    from app.jobs.scheduler import previous_iso_week

    return previous_iso_week(today)
