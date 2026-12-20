"""Week-over-week comparison of two finished weekly runs. Deterministic, no model call, no database access.

Theme names are reworded by the model every week ("Fees and Charges" -> "High Brokerage Charges"), so a theme is matched to last
week's by its name first, then by the meaning of its name and description. Matching on the stored review centroids was tried
and rejected: on four real weeks the centroids of complaint themes were all 0.75-0.98 apart, so a "match" would have been a
guess (a "worst for U..." theme matched a "deducting money" theme at 0.977). Name meaning separated them cleanly.

Nothing is invented: a theme with no confident match is reported as such, never as "new" or "gone", and a rise or fall needs
both the share and the count to move.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

# Tuned on real weeks 46-50 (see Docs/planned-changes.md item 6): every pair above these was the same topic, every wrong pair
# (e.g. "Missing Deposit Payments" vs "Poor Customer Support", 0.72) fell below.
MIN_SIMILARITY = 0.78
# the best match must beat the runner-up by this much, so two close candidates are not guessed between (0.08 wrongly rejected a
# correct praise match whose runner-up was 0.07 behind)
MIN_MARGIN = 0.05
MIN_POINTS = 3.0  # share change (percentage points) and ...
MIN_COUNT = 3  # ... review-count change that both have to be reached to call a theme growing or declining
LOW_VOLUME = 50  # fewer themed reviews than this in either week: say so, a few reviews are not a trend


@dataclass(frozen=True)
class ThemeIn:
    label: str
    count: int
    vec: tuple[float, ...] | None = None  # embedding of "label. description"; None = match by exact name only


@dataclass
class ThemeChange:
    label: str
    count: int
    share: float
    trend: str  # growing | declining | stable | no_match
    match: str | None = None  # "same name" | "similar name" | None
    prev_label: str | None = None
    prev_count: int | None = None
    prev_share: float | None = None
    delta_points: float | None = None
    delta_count: int | None = None


@dataclass
class Comparison:
    rows: list[ThemeChange]
    not_matched_last_week: list[str] = field(default_factory=list)  # last week's themes nothing this week matched
    biggest: ThemeChange | None = None
    total: int = 0
    prev_total: int = 0
    low_volume: bool = False


def _norm(s: str) -> str:
    return " ".join(s.casefold().split())


def _match(cur: Sequence[ThemeIn], prev: Sequence[ThemeIn]) -> dict[int, tuple[int, str]]:
    """current index -> (previous index, how it matched). One to one."""
    out: dict[int, tuple[int, str]] = {}
    taken: set[int] = set()
    for i, c in enumerate(cur):
        for j, p in enumerate(prev):
            if j not in taken and _norm(c.label) == _norm(p.label):
                out[i] = (j, "same name")
                taken.add(j)
                break
    left_c = [i for i in range(len(cur)) if i not in out and cur[i].vec is not None]
    left_p = [j for j in range(len(prev)) if j not in taken and prev[j].vec is not None]
    if not left_c or not left_p:
        return out
    a = np.asarray([cur[i].vec for i in left_c], dtype=np.float32)
    b = np.asarray([prev[j].vec for j in left_p], dtype=np.float32)
    a /= np.linalg.norm(a, axis=1, keepdims=True) + 1e-9
    b /= np.linalg.norm(b, axis=1, keepdims=True) + 1e-9
    sim = a @ b.T
    for r, i in enumerate(left_c):
        col = int(sim[r].argmax())
        best = float(sim[r, col])
        others = np.delete(sim[r], col)
        margin = best - float(others.max()) if others.size else best
        back = int(sim[:, col].argmax()) == r  # mutual best: the previous theme must also pick this one
        if best >= MIN_SIMILARITY and margin >= MIN_MARGIN and back:
            out[i] = (left_p[col], "similar name")
    return out


def compare(cur: Sequence[ThemeIn], prev: Sequence[ThemeIn]) -> Comparison:
    # share is of the themed reviews, not of all reviews: short praise is counted in the praise theme and short complaints are
    # left unthemed, so all reviews would move every share
    total, prev_total = sum(t.count for t in cur), sum(t.count for t in prev)
    matched = _match(cur, prev)
    rows: list[ThemeChange] = []
    for i, c in enumerate(cur):
        share = 100.0 * c.count / total if total else 0.0
        row = ThemeChange(label=c.label, count=c.count, share=share, trend="no_match")
        if i in matched and prev_total:
            j, how = matched[i]
            p = prev[j]
            p_share = 100.0 * p.count / prev_total
            d_pts, d_cnt = share - p_share, c.count - p.count
            big = abs(d_pts) >= MIN_POINTS and abs(d_cnt) >= MIN_COUNT and (d_pts > 0) == (d_cnt > 0)
            row.trend = ("growing" if d_pts > 0 else "declining") if big else "stable"
            row.match, row.prev_label, row.prev_count, row.prev_share = how, p.label, p.count, p_share
            row.delta_points, row.delta_count = d_pts, d_cnt
        rows.append(row)
    used = {j for j, _ in matched.values()}
    moved = [r for r in rows if r.trend in ("growing", "declining")]
    return Comparison(
        rows=rows,
        not_matched_last_week=[p.label for j, p in enumerate(prev) if j not in used],
        biggest=max(moved, key=lambda r: abs(r.delta_points or 0.0)) if moved else None,
        total=total,
        prev_total=prev_total,
        low_volume=min(total, prev_total) < LOW_VOLUME,
    )


def sentence(r: ThemeChange) -> str:
    """The comparison as plain words, from a template: a model never writes it."""
    if r.trend == "no_match" or r.delta_points is None or r.prev_share is None:
        return f"{r.label}: {r.share:.0f}% of this week's themed reviews; no confident match with last week's themes."
    if r.trend == "stable":
        return f"{r.label} held steady: {r.prev_share:.0f}% to {r.share:.0f}% ({r.delta_points:+.1f} pts)."
    verb = "grew" if r.trend == "growing" else "fell"
    return f"{r.label} {verb} from {r.prev_share:.0f}% to {r.share:.0f}% ({r.delta_points:+.1f} pts, {r.delta_count:+d} reviews)."
