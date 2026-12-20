"""Phase 6/8: the weekly loop, end to end with a scripted model and a fake embedder (impl 10, 12 tests)."""

import csv

import pytest
from sqlalchemy import func, select

from app.db.models import (
    Confusion,
    Explainer,
    PendingAction,
    Pulse,
    PulseQuote,
    PulseRepeatedQuestion,
    Question,
    Review,
    Theme,
    ThemeReview,
    WeeklyRun,
)
from app.pipelines import connect, weekly_loop
from app.pipelines.questions import create_question
from app.pipelines.weekly_loop import MAX_WORDS, Ctx, run_weekly, validate_run, word_count
from app.settings import settings

THEMES = {
    "kyc": "My kyc verification keeps getting rejected even after I upload every document again",
    "payment": "The payment failed twice and my bank still deducted the money from my account",
    "withdraw": "Withdraw request is stuck for days and the money has not reached my bank yet",
    "crash": "The app crash every time I open the portfolio screen after the latest update",
}
DAYS = ["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-05", "2026-12-06"]


def write_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["review_id", "date", "iso_week", "rating", "text", "app_version"])
        w.writerows(rows)


def reviews(n_per_theme, extra=()):
    rows, i = [], 0
    for k, base in enumerate(THEMES.values()):
        for j in range(n_per_theme[k] if isinstance(n_per_theme, list) else n_per_theme):
            rows.append([f"r{i}", DAYS[i % 7], "2026-W49", 1 + (k % 3), f"{base} number {j}", "1.0"])
            i += 1
    rows += list(extra)
    return rows


@pytest.fixture
def csv_path(tmp_path, monkeypatch):
    p = tmp_path / "reviews.csv"
    monkeypatch.setattr(settings, "reviews_csv_path", str(p))
    monkeypatch.setattr(settings, "gdoc_pulse_doc_id", "doc-1")
    monkeypatch.setattr(settings, "gmail_pulse_to", ["growth@example.com"])
    return p


def go(factory, store, allowlist, **kw):
    return run_weekly(2026, 49, factory=factory, store=store, allowlist=allowlist, **kw)


def test_full_run_reaches_awaiting_approval_with_four_pending_actions(factory, store, allowlist, script, csv_path):
    write_csv(csv_path, reviews(30))
    rid = go(factory, store, allowlist)
    with factory() as s:
        run = s.get(WeeklyRun, rid)
        assert (run.status, run.step, run.attention_reason) == ("awaiting_approval", "create_actions", None)
        assert run.stats["reviews"] == 120 and run.stats["short_excluded"] == 0
        themes = s.scalars(select(Theme).where(Theme.weekly_run_id == rid).order_by(Theme.rank)).all()
        assert 3 <= len(themes) <= 5 and [t.is_top3 for t in themes][:3] == [True] * 3
        assert all(
            s.scalar(select(func.count()).select_from(ThemeReview).where(ThemeReview.theme_id == t.id)) for t in themes
        )
        assert len({t.label for t in themes}) == len(themes)
        pulse = s.scalars(select(Pulse)).one()
        assert word_count(pulse.body) <= MAX_WORDS and pulse.word_count == word_count(pulse.body)
        quotes = s.scalars(select(PulseQuote)).all()
        assert len(quotes) == 3 and all(f'"{s.get(Review, q.review_id).text}"' in pulse.body for q in quotes)
        assert len(pulse.actions) == 3 and "Week 49, 30 Nov – 06 Dec 2026" in pulse.body
        ex = s.scalars(select(Explainer)).one()
        assert (
            ex.status == "pending_approval"
            and len(ex.links) == 2
            and 1 <= len(ex.bullets) <= 6
            and ex.code == "CE-2026-W49-01"
        )
        acts = s.scalars(select(PendingAction)).all()
        assert sorted(a.type for a in acts) == [
            "GDOC_APPEND_EXPLAINER",
            "GDOC_APPEND_PULSE",
            "GMAIL_DRAFT_PULSE",
            "PUBLISH_CANONICAL_EXPLAINER",
        ]
        assert {a.status for a in acts} == {"awaiting_approval"} and all(len(a.payload_hash) == 64 for a in acts)
        assert validate_run(s, Ctx(factory, store, allowlist, rid, 2026, 49)) == []
        assert s.scalar(select(func.count()).select_from(Confusion)) == 1


def test_rerun_without_force_is_a_no_op_and_force_makes_a_new_revision(factory, store, allowlist, script, csv_path):
    write_csv(csv_path, reviews(30))
    first = go(factory, store, allowlist)
    assert go(factory, store, allowlist) == first
    second = go(factory, store, allowlist, force=True)
    with factory() as s:
        assert second != first and s.get(WeeklyRun, second).revision == 2
        assert s.get(WeeklyRun, second).status == "awaiting_approval"
        assert s.scalar(select(func.count()).select_from(Review)) == 120  # the CSV was not imported twice


def test_low_volume_week_still_produces_a_pulse_and_says_so(factory, store, allowlist, script, csv_path):
    write_csv(csv_path, reviews([3, 3, 2, 2]))
    rid = go(factory, store, allowlist)
    with factory() as s:
        assert s.get(WeeklyRun, rid).status == "awaiting_approval"
        assert s.scalar(select(func.count()).select_from(Theme)) == 1
        assert "low review volume" in s.scalars(select(Pulse)).one().body


def test_empty_week_needs_attention(factory, store, allowlist, script, csv_path):
    write_csv(csv_path, [["x", "2026-01-05", "2026-W02", "5", "great app for investing in funds", "1"]])
    rid = go(factory, store, allowlist)
    with factory() as s:
        run = s.get(WeeklyRun, rid)
        assert run.status == "needs_attention" and "no reviews" in run.attention_reason


def test_short_reviews_are_counted_but_not_clustered(factory, store, allowlist, script, csv_path):
    extra = [[f"s{i}", DAYS[i % 7], "2026-W49", "5", "good app", "1"] for i in range(10)]
    write_csv(csv_path, reviews(30, extra))
    rid = go(factory, store, allowlist)
    with factory() as s:
        st = s.get(WeeklyRun, rid).stats
        assert (st["reviews"], st["clustered"], st["short_excluded"]) == (130, 120, 10)
        assert "10 too short to theme" in s.scalars(select(Pulse)).one().body


def test_pii_reviews_are_redacted_dropped_or_kept_out_of_quotes(factory, store, allowlist, script, csv_path):
    pii = [
        [
            "p1",
            DAYS[0],
            "2026-W49",
            "1",
            "withdraw stuck please call me on 9876543210 about my withdraw request today",
            "1",
        ],
        ["p2", DAYS[1], "2026-W49", "1", "9876543210 9876543211 ABCDE1234F", "1"],  # mostly PII: dropped
    ]
    write_csv(csv_path, reviews(30, pii))
    rid = go(factory, store, allowlist)
    with factory() as s:
        texts = [str(r.text) for r in s.scalars(select(Review))]
        assert not any("9876543210" in t or "ABCDE1234F" in t for t in texts)
        assert s.scalars(select(Review).where(Review.external_review_id == "p2")).first() is None
        p1 = s.scalars(select(Review).where(Review.external_review_id == "p1")).one()
        assert p1.had_pii and "[REDACTED_PHONE]" in p1.text
        assert p1.id not in {q.review_id for q in s.scalars(select(PulseQuote))}
        assert s.get(WeeklyRun, rid).status == "awaiting_approval"


def test_crashed_run_resumes_after_the_last_completed_step_without_duplicates(
    factory, store, allowlist, script, csv_path, monkeypatch
):
    write_csv(csv_path, reviews(30))
    from app.agents.weekly import steps

    real = steps.label_theme
    monkeypatch.setattr(steps, "label_theme", lambda **k: (_ for _ in ()).throw(RuntimeError("boom")))
    with pytest.raises(RuntimeError):
        go(factory, store, allowlist)
    with factory() as s:
        run = s.scalars(select(WeeklyRun)).one()
        assert (run.status, run.step) == ("failed", "cluster")
        before = s.scalar(select(func.count()).select_from(Theme))
    monkeypatch.setattr(steps, "label_theme", real)
    rid = go(factory, store, allowlist)
    with factory() as s:
        assert s.get(WeeklyRun, rid).status == "awaiting_approval"
        assert s.scalar(select(func.count()).select_from(Theme)) == before  # resumed at `label`, cluster not repeated
        assert s.scalar(select(func.count()).select_from(WeeklyRun)) == 1


def test_duplicate_theme_names_are_made_unique(factory, store, allowlist, script, csv_path):
    script.duplicate_labels = True
    write_csv(csv_path, reviews(30))
    rid = go(factory, store, allowlist)
    with factory() as s:
        labels = [t.label for t in s.scalars(select(Theme).where(Theme.weekly_run_id == rid))]
        assert len(labels) == len(set(x.lower() for x in labels)) and len(labels) >= 3


def test_pulse_over_250_words_is_retried_then_needs_attention(factory, store, allowlist, script, csv_path):
    script.pulse_words = 120
    write_csv(csv_path, reviews(30))
    rid = go(factory, store, allowlist)
    with factory() as s:
        run = s.get(WeeklyRun, rid)
        assert run.status == "needs_attention" and "pulse" in run.attention_reason
        assert script.calls.count("pulse") == 3 and s.scalar(select(func.count()).select_from(Pulse)) == 0


def test_explainer_needs_two_official_sources(factory, store, allowlist, script, csv_path):
    script.explainer_single_source = True
    write_csv(csv_path, reviews(30))
    rid = go(factory, store, allowlist)
    with factory() as s:
        run = s.get(WeeklyRun, rid)
        assert run.status == "needs_attention" and "explainer" in run.attention_reason
        assert s.scalar(select(func.count()).select_from(PendingAction)) == 0  # nothing reaches the approval gate


def test_explainer_failure_names_the_rule_that_was_broken(factory, store, allowlist, script, csv_path):
    script.explainer_single_source = True
    write_csv(csv_path, reviews(30))
    rid = go(factory, store, allowlist)
    with factory() as s:
        reason = s.get(WeeklyRun, rid).attention_reason
        assert "failed its checks twice" in reason
        assert "at least 2 different official documents" in reason  # the real reason, not just "failed"


def test_explainer_uses_one_writer_call_and_one_relevance_check(factory, store, allowlist, script, csv_path):
    write_csv(csv_path, reviews(30))
    rid = go(factory, store, allowlist)
    with factory() as s:
        assert s.get(WeeklyRun, rid).status == "awaiting_approval"
    assert script.calls.count("explainer") == 1 and script.calls.count("relevance") == 1


def test_context_spreads_excerpts_over_documents_and_shows_only_what_it_registers(store, allowlist):
    from app.agents.rag_agent import Toolbox

    tb = Toolbox(store, allowlist)
    ctx = tb.context("exit load kyc", limit=6, per_doc=1)
    assert "[chunk_id: c1]" in ctx and "[chunk_id: c2]" in ctx
    assert set(tb.seen) == {"c1", "c2"}


def test_judge_flagged_off_topic_bullets_are_dropped_or_the_run_fails(
    factory, store, allowlist, script, csv_path, monkeypatch
):
    monkeypatch.setattr(weekly_loop, "MAX_CONFUSION_TRIES", 1)
    script.explainer_off_topic = [2]  # of two bullets, one remains -> only one document -> repaired once, then fails
    write_csv(csv_path, reviews(30))
    rid = go(factory, store, allowlist)
    with factory() as s:
        run = s.get(WeeklyRun, rid)
        assert run.status == "needs_attention" and "at least 2 different official documents" in run.attention_reason
        assert s.scalar(select(func.count()).select_from(Explainer)) == 0
    assert script.calls.count("explainer") == 2  # one writer call plus one repair turn


def test_context_puts_the_preferred_host_first(store, allowlist):
    from app.agents.rag_agent import Toolbox

    tb = Toolbox(store, allowlist)
    ctx = tb.context("exit load kyc", prefer_host="sebi.gov.in", prefer_limit=1, limit=2)
    assert ctx.index("[chunk_id: c2]") < ctx.index("[chunk_id: c1]")  # c2 is the sebi.gov.in chunk
    assert tb.context("exit load kyc", prefer_host="sebi.gov.in", prefer_limit=1, limit=1).startswith("[chunk_id: c2]")


def _ask_factual(factory, n, text="What is exit load?", week_now=None):
    with factory() as s, s.begin():
        for _ in range(n):
            q = create_question(s, text, now=week_now)
            connect.assign_question_cluster(s, q, "What is exit load?", "exit_load", None)


def test_five_repeats_in_a_week_surface_in_the_pulse(factory, store, allowlist, script, csv_path):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    now = datetime(2026, 12, 3, 12, tzinfo=ZoneInfo("Asia/Kolkata"))  # inside ISO week 2026-W49
    _ask_factual(factory, 5, week_now=now)
    write_csv(csv_path, reviews(30))
    rid = go(factory, store, allowlist)
    with factory() as s:
        body = s.scalars(select(Pulse)).one().body
        assert "Repeated support questions" in body and '"What is exit load?" (5×)' in body
        assert s.scalars(select(PulseRepeatedQuestion)).one().count == 5
        assert s.get(WeeklyRun, rid).stats["repeated"][0]["n"] == 5


def test_four_repeats_do_not_surface(factory):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    now = datetime(2026, 12, 3, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    _ask_factual(factory, 4, week_now=now)
    with factory() as s:
        assert connect.repeated_questions(s, 2026, 49) == []
        assert s.scalar(select(func.count()).select_from(Question)) == 4
    _ask_factual(factory, 1, week_now=now)
    with factory() as s:
        assert [r.n for r in connect.repeated_questions(s, 2026, 49)] == [5]
        assert connect.repeated_questions(s, 2026, 50) == []


# ---- quality fixes found in the first live weekly runs ----
def test_complaint_themes_in_the_same_category_are_merged(factory, store, allowlist, script, csv_path):
    script.category_for = {"kyc": "fees_charges", "payment": "fees_charges"}  # two clusters, one topic
    write_csv(csv_path, reviews(30))
    rid = go(factory, store, allowlist)
    with factory() as s:
        run = s.get(WeeklyRun, rid)
        assert run.status == "awaiting_approval"
        themes = s.scalars(select(Theme).where(Theme.weekly_run_id == rid)).all()
        assert len(themes) == 3 and run.stats["themes"] == 3
        merged = max(themes, key=lambda t: t.review_count)
        assert merged.review_count == 60
        n = s.scalar(select(func.count()).select_from(ThemeReview).where(ThemeReview.theme_id == merged.id))
        assert n == 60
        # every review still belongs to exactly one live theme
        assert s.scalar(select(func.count()).select_from(ThemeReview)) == 120
        assert sum(t.review_count for t in themes) == 120
        assert validate_run(s, Ctx(factory, store, allowlist, rid, 2026, 49)) == []


def test_praise_is_never_merged_into_a_complaint_theme(factory, store, allowlist, script, csv_path):
    script.category_for = {"kyc": "app_performance", "crash": "app_performance"}
    rows = reviews(30)
    for r in rows:
        if "crash" in r[4]:
            r[3] = 5  # the crash-worded cluster is happy here, so it must stay apart
    write_csv(csv_path, rows)
    rid = go(factory, store, allowlist)
    with factory() as s:
        assert len(s.scalars(select(Theme).where(Theme.weekly_run_id == rid)).all()) == 4


def test_explainer_that_does_not_answer_the_confusion_needs_attention(factory, store, allowlist, script, csv_path):
    script.explainer_relevant = False
    write_csv(csv_path, reviews(30))
    rid = go(factory, store, allowlist)
    with factory() as s:
        run = s.get(WeeklyRun, rid)
        assert run.status == "needs_attention"
        assert "do not answer this confusion" in run.attention_reason
        assert s.scalar(select(func.count()).select_from(Explainer)) == 0
        assert s.scalar(select(func.count()).select_from(PendingAction)) == 0


def test_short_low_rated_reviews_are_counted_in_the_pulse_header(factory, store, allowlist, script, csv_path):
    extra = [[f"s{i}", DAYS[i % 7], "2026-W49", 1, "fraud app", "1.0"] for i in range(7)]
    extra += [[f"p{i}", DAYS[i % 7], "2026-W49", 5, "nice app", "1.0"] for i in range(5)]
    write_csv(csv_path, reviews(30, extra=extra))
    rid = go(factory, store, allowlist)
    with factory() as s:
        run = s.get(WeeklyRun, rid)
        assert run.stats["short_excluded"] == 12 and run.stats["short_low_rated"] == 7
        assert "12 too short to theme, 7 of them rated 1-3 stars" in s.scalars(select(Pulse)).one().body


def test_run_detail_exposes_repeated_questions_for_the_frontend(factory, store, allowlist, script, csv_path):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from app.api.weekly import run_detail

    _ask_factual(factory, 5, week_now=datetime(2026, 12, 3, 12, tzinfo=ZoneInfo("Asia/Kolkata")))  # inside 2026-W49
    write_csv(csv_path, reviews(30))
    rid = go(factory, store, allowlist)
    with factory() as s:
        d = run_detail(rid, s, None)
    assert d["repeated_questions"] and d["repeated_questions"][0]["count"] == 5
    assert set(d["repeated_questions"][0]) == {"cluster_id", "canonical_text", "count"}


def test_week_lock_is_released_after_a_run(factory, store, allowlist, script, csv_path):
    """Postgres only: close() returns a connection to the pool, so the advisory lock must be released explicitly, else every
    later run of the same week reads as 'already running' (-1). On SQLite there is no lock, so this passes trivially."""
    write_csv(csv_path, reviews(30))
    runs = [go(factory, store, allowlist, force=bool(i)) for i in range(4)]  # more runs than pooled connections
    assert -1 not in runs


# ---- the corpus may not answer the first confusion: a different one is tried before a human is needed ----


def test_a_second_confusion_is_tried_when_the_documents_do_not_answer_the_first(
    factory, store, allowlist, script, csv_path
):
    script.relevance_sequence = [False]  # the judge rejects the first explainer, accepts the next
    write_csv(csv_path, reviews(30))
    rid = go(factory, store, allowlist)
    with factory() as s:
        run = s.get(WeeklyRun, rid)
        assert run.status == "awaiting_approval", run.attention_reason
        conf = s.scalars(select(Confusion).where(Confusion.weekly_run_id == rid)).one()
        pulse = s.scalars(select(Pulse).where(Pulse.weekly_run_id == rid)).one()
        assert (
            conf.statement == "Why is the exit load charged on redemption?"
        )  # the answered confusion replaced the first
        assert run.stats["confusions_skipped"] == ["Why does the withdrawal take so long to arrive?"]
        assert len(s.scalars(select(Explainer).where(Explainer.weekly_run_id == rid)).all()) == 1
        assert pulse.body  # the pulse is written after the explainer, from the final confusion
    assert script.calls.count("confusion") == 2 and script.calls.index("explainer") < script.calls.index("pulse")


def test_the_run_stops_for_a_human_only_after_every_confusion_failed(factory, store, allowlist, script, csv_path):
    script.explainer_relevant = False
    write_csv(csv_path, reviews(30))
    rid = go(factory, store, allowlist)
    with factory() as s:
        run = s.get(WeeklyRun, rid)
        assert run.status == "needs_attention" and "3 confusions tried" in run.attention_reason
        assert s.scalar(select(func.count()).select_from(PendingAction)) == 0
    assert script.calls.count("confusion") == 3  # the first plus two alternatives
    assert script.calls.count("relevance") == weekly_loop.MAX_CONFUSION_TRIES


COLS = ["review_id", "date", "iso_week", "rating", "text", "app_version"]


def test_empty_week_is_read_from_the_play_store_when_fetching_is_on(
    factory, store, allowlist, script, csv_path, monkeypatch
):
    """No CSV for the week: the loop reads the public Play Store page itself, then themes and drafts as usual."""
    import app.scripts.collect_reviews as collector

    write_csv(csv_path, [["x", "2026-01-05", "2026-W02", "5", "great app for investing in funds", "1"]])
    monkeypatch.setattr(settings, "play_store_fetch", True)
    monkeypatch.setattr(
        collector, "collect", lambda start, end, **kw: ([dict(zip(COLS, r, strict=True)) for r in reviews(30)], {})
    )
    rid = go(factory, store, allowlist)
    with factory() as s:
        run = s.get(WeeklyRun, rid)
        assert run.status == "awaiting_approval", run.attention_reason
        assert s.scalar(select(func.count()).select_from(Review).where(Review.upload_id.is_not(None))) > 100


def test_a_play_store_failure_is_reported_not_raised(factory, store, allowlist, script, csv_path, monkeypatch):
    import app.scripts.collect_reviews as collector

    write_csv(csv_path, [["x", "2026-01-05", "2026-W02", "5", "great app for investing in funds", "1"]])
    monkeypatch.setattr(settings, "play_store_fetch", True)

    def boom(start, end, **kw):
        raise ConnectionError("no route to host")

    monkeypatch.setattr(collector, "collect", boom)
    rid = go(factory, store, allowlist)
    with factory() as s:
        run = s.get(WeeklyRun, rid)
        assert run.status == "needs_attention" and "could not read the Play Store" in run.attention_reason


def test_short_praise_is_counted_in_the_praise_theme_and_never_reaches_a_prompt(
    factory, store, allowlist, script, csv_path
):
    praise = [
        [
            f"g{i}",
            DAYS[i % 7],
            "2026-W49",
            5,
            f"Great app and very smooth to use for my monthly investing number {i}",
            "1.0",
        ]
        for i in range(30)
    ]
    short_praise = [[f"p{i}", DAYS[i % 7], "2026-W49", 5, "good app", "1.0"] for i in range(10)]
    short_low = [[f"s{i}", DAYS[i % 7], "2026-W49", 1, "fraud app", "1.0"] for i in range(3)]
    write_csv(csv_path, reviews(30, extra=praise + short_praise + short_low))
    rid = go(factory, store, allowlist)
    with factory() as s:
        run = s.get(WeeklyRun, rid)
        st = run.stats
        assert (st["reviews"], st["clustered"]) == (163, 150)
        assert (st["short_praise"], st["short_excluded"], st["short_low_rated"]) == (10, 3, 3)
        assert st["reviews_analysed"] == 160  # every theme member, including the counted short praise
        themes = s.scalars(select(Theme).where(Theme.weekly_run_id == rid)).all()
        praise_theme = max(themes, key=lambda t: t.review_count)
        assert praise_theme.review_count == 40
        short_ids = set(s.scalars(select(Review.id).where(Review.external_review_id.like("p%"))))
        assert len(short_ids) == 10
        in_praise = set(s.scalars(select(ThemeReview.review_id).where(ThemeReview.theme_id == praise_theme.id)))
        assert short_ids <= in_praise
        assert all(
            rid_ not in {i for i, _ in weekly_loop._theme_reviews(s, praise_theme.id, 500)} for rid_ in short_ids
        )
        body = s.scalars(select(Pulse)).one().body
        assert "10 short praise counted in the praise theme, 3 too short to theme, 3 of them rated 1-3 stars" in body


def test_a_huge_praise_theme_never_takes_a_top_three_slot_in_the_finished_run(
    factory, store, allowlist, script, csv_path
):
    """Found live (weeks 46 and 47): the rank step after labelling re-sorted by volume and put 'General App Praise' (632 of 713
    reviews) second, so the pulse reported praise as a top theme."""
    praise = [
        [
            f"g{i}",
            DAYS[i % 7],
            "2026-W49",
            5,
            f"Great app and very smooth to use for my monthly investing number {i}",
            "1.0",
        ]
        for i in range(400)
    ]
    write_csv(csv_path, reviews(30, extra=praise))
    rid = go(factory, store, allowlist)
    with factory() as s:
        themes = s.scalars(select(Theme).where(Theme.weekly_run_id == rid).order_by(Theme.rank)).all()
        biggest = max(themes, key=lambda t: t.review_count)
        assert biggest.review_count >= 400 and not biggest.is_top3 and biggest.rank == len(themes)
        assert [t.is_top3 for t in themes] == [True, True, True] + [False] * (len(themes) - 3)


def test_rate_limited_providers_stop_the_run_for_a_retry_instead_of_failing_the_week(
    factory, store, allowlist, script, csv_path, monkeypatch
):
    """Found live: with free-tier quotas used up the confusion step raised ProviderUnavailable and the week was marked
    'failed: error in step confusion'. It is a wait, not a failure, and the finished steps are kept."""
    from app.llm.providers import ProviderUnavailable

    write_csv(csv_path, reviews(30))
    real = weekly_loop.STEP_FUNCS["confusion"]

    def limited(*_a, **_k):
        raise ProviderUnavailable("groq rate limited, quota resets in 864s")

    monkeypatch.setitem(weekly_loop.STEP_FUNCS, "confusion", limited)
    rid = go(factory, store, allowlist)
    with factory() as s:
        run = s.get(WeeklyRun, rid)
        assert run.status == "needs_attention" and "rate limited at step confusion" in run.attention_reason
        assert run.step == "rank" and s.scalar(select(func.count()).select_from(Theme)) > 0  # earlier steps kept
    monkeypatch.setitem(weekly_loop.STEP_FUNCS, "confusion", real)
    assert go(factory, store, allowlist) == rid
    with factory() as s:
        assert s.get(WeeklyRun, rid).status == "awaiting_approval"
