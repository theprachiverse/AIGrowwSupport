"""Weekly clustering: complaints are split from praise and outrank it (measured on real reviews, see cluster.py)."""

import numpy as np

from app.pipelines.weekly.cluster import cluster_reviews, rank_score


def _blob(axis: int, n: int, rng: np.random.Generator) -> np.ndarray:
    v = np.zeros((n, 16), dtype=np.float32)
    v[:, axis] = 1.0
    return v + rng.normal(0, 0.03, v.shape).astype(np.float32)


def test_big_praise_cluster_does_not_take_a_top_slot_from_complaints():
    rng = np.random.default_rng(0)
    X = np.vstack([_blob(0, 40, rng), _blob(1, 40, rng), _blob(2, 40, rng), _blob(3, 120, rng)])
    ratings = [1] * 40 + [2] * 40 + [1] * 40 + [5] * 120
    texts = [f"review text number {i} about topic" for i in range(len(ratings))]
    themes = cluster_reviews(X, texts, ratings)
    assert len(themes) <= 5
    top3 = themes[:3]
    assert all(all(ratings[m] <= 3 for m in t.members) for t in top3)  # complaints only
    assert {len(t.members) for t in themes} >= {120}  # praise is still reported, just not in the top three
    assert len(themes[-1].members) == 120


def test_few_complaints_fall_back_to_plain_clustering():
    rng = np.random.default_rng(1)
    X = np.vstack([_blob(0, 30, rng), _blob(1, 30, rng)])
    ratings = [5] * 55 + [1] * 5  # only 5 complaints: too thin to split out
    themes = cluster_reviews(X, ["some review words here"] * 60, ratings)
    assert 1 <= len(themes) <= 5 and sum(len(t.members) for t in themes) == 60


def test_rank_score_prefers_unhappy_volume_but_keeps_a_floor():
    assert rank_score(30, 1.5) > rank_score(100, 4.9)
    assert rank_score(100, 5.0) == 25.0  # a large happy theme is never scored zero


def test_pulse_theme_lines_in_the_wrong_order_are_detected() -> None:
    """Found in the first live weekly run: 'Hidden Charges: users praise the app interface'."""
    from types import SimpleNamespace as N

    from app.pipelines.weekly_loop import misaligned_theme_lines

    top = [
        N(
            label="High Fees & Charges",
            description="Users report excessive brokerage fees, hidden costs and fee structures.",
        ),
        N(label="Hidden Charges", description="Users report hidden fees and excessive charges when using the app."),
        N(label="User Friendly App", description="Users praise the app as easy, simple and intuitive for investing."),
    ]
    swapped = [
        "Users report high brokerage fees.",
        "Users praise the app interface as easy and intuitive.",
        "Users report hidden fees and deductions.",
    ]
    ordered = [
        "Users report high brokerage fees.",
        "Users report unexpected hidden charges.",
        "Users find the app easy and simple to use.",
    ]
    assert misaligned_theme_lines(top, swapped)
    assert misaligned_theme_lines(top, ordered) == []


def test_praise_never_outranks_small_complaint_themes_even_when_it_is_most_reviews():
    """Found live on week 46: 632 of 713 reviews were praise, so its volume beat three real complaint themes of 50, 20 and 11
    reviews and took a top-3 slot ("Top 3 cover 98% of reviews")."""
    rng = np.random.default_rng(2)
    X = np.vstack([_blob(0, 50, rng), _blob(1, 20, rng), _blob(2, 14, rng), _blob(3, 600, rng)])
    ratings = [1] * 50 + [2] * 20 + [1] * 14 + [5] * 600
    themes = cluster_reviews(X, [f"review text number {i} about topic" for i in range(len(ratings))], ratings)
    assert all(all(ratings[m] <= 3 for m in t.members) for t in themes[:3])
    assert all(ratings[m] >= 4 for m in themes[-1].members) and len(themes[-1].members) == 600
