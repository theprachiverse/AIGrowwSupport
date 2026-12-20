"""Week-over-week comparison: deterministic, and never invents a trend (planned item 6)."""

import numpy as np

from app.pipelines.weekly.compare import LOW_VOLUME, ThemeIn, compare, sentence


def _v(*xs: float) -> tuple[float, ...]:
    return tuple(xs)


def test_same_name_is_matched_and_share_not_count_drives_the_trend():
    prev = [ThemeIn("Fees and Charges", 50), ThemeIn("Praise", 600)]
    cur = [ThemeIn("Fees and Charges", 100), ThemeIn("Praise", 1200)]  # volume doubled, shares identical
    c = compare(cur, prev)
    assert [r.trend for r in c.rows] == ["stable", "stable"] and c.biggest is None
    assert c.rows[0].match == "same name" and round(c.rows[0].delta_points, 1) == 0.0


def test_growing_and_declining_need_both_the_share_and_the_count_to_move():
    prev = [ThemeIn("A", 20), ThemeIn("B", 40), ThemeIn("C", 140)]
    cur = [ThemeIn("A", 50), ThemeIn("B", 41), ThemeIn("C", 109)]
    c = compare(cur, prev)
    assert [r.trend for r in c.rows] == ["growing", "stable", "declining"]
    assert c.biggest is c.rows[0] or c.biggest is c.rows[2]
    assert "grew from 10% to 25%" in sentence(c.rows[0]) and "fell" in sentence(c.rows[2])


def test_a_theme_without_a_confident_match_is_reported_as_such_not_as_new():
    prev = [ThemeIn("Login problems", 30, _v(1, 0, 0))]
    cur = [ThemeIn("Dark mode request", 30, _v(0, 1, 0))]  # nothing alike
    c = compare(cur, prev)
    assert c.rows[0].trend == "no_match" and c.rows[0].prev_share is None and c.rows[0].delta_points is None
    assert c.not_matched_last_week == ["Login problems"]
    assert "no confident match" in sentence(c.rows[0])


def test_reworded_names_match_by_meaning_only_when_it_is_clear_and_mutual():
    fees_old, perf_old = _v(1, 0.1, 0), _v(0, 1, 0.1)
    fees_new, perf_new = _v(0.95, 0.2, 0), _v(0.05, 1, 0.2)
    c = compare([ThemeIn("High Brokerage Charges", 40, fees_new), ThemeIn("App Freezing", 20, perf_new)],
                [ThemeIn("Fees and Charges", 20, fees_old), ThemeIn("App Performance Issues", 20, perf_old)])  # fmt: skip
    assert [r.prev_label for r in c.rows] == ["Fees and Charges", "App Performance Issues"]
    assert all(r.match == "similar name" for r in c.rows)


def test_two_close_candidates_are_not_guessed_between():
    a = _v(1, 0, 0)
    prev = [ThemeIn("One", 20, _v(0.99, 0.1, 0)), ThemeIn("Two", 20, _v(0.98, 0.12, 0))]
    c = compare([ThemeIn("New wording", 20, a)], prev)
    assert c.rows[0].trend == "no_match"  # best beats the runner-up by far less than the margin


def test_matching_is_one_to_one():
    v = _v(1, 0, 0)
    c = compare([ThemeIn("Fees", 20, v), ThemeIn("Fees again", 20, v)], [ThemeIn("Fees", 20, v)])
    assert sum(r.trend != "no_match" for r in c.rows) == 1


def test_low_volume_is_flagged_and_an_empty_previous_week_does_not_divide_by_zero():
    assert compare([ThemeIn("A", LOW_VOLUME - 1)], [ThemeIn("A", 500)]).low_volume
    assert not compare([ThemeIn("A", 500)], [ThemeIn("A", 500)]).low_volume
    c = compare([ThemeIn("A", 10)], [ThemeIn("A", 0)])
    assert c.rows[0].trend == "no_match"


def test_no_numpy_array_leaks_into_the_result():
    c = compare([ThemeIn("A", 5, _v(1, 0))], [ThemeIn("B", 5, _v(1, 0))])
    assert not any(isinstance(v, np.ndarray) for r in c.rows for v in r.__dict__.values())
