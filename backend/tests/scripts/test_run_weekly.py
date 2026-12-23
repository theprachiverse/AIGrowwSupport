"""The scheduled weekly-pulse job (app/scripts/run_weekly.py): which week it picks, what each outcome exits with, and
that running it twice does the work once."""

from datetime import UTC, date, datetime

import pytest
from sqlalchemy import func, select

from app.db.models import PendingAction, Review, WeeklyRun
from app.jobs import scheduler
from app.llm.client import LLMUnavailable
from app.pipelines import weekly_loop
from app.scripts.run_weekly import EXIT_ATTENTION, EXIT_DONE, EXIT_FAILED, main
from tests.pipelines.test_weekly_loop import reviews, write_csv


def _run_row(factory, status: str, reason: str | None = None) -> int:
    with factory() as s, s.begin():
        run = WeeklyRun(
            iso_year=2026, iso_week=49, revision=1, status=status, attention_reason=reason, started_at=datetime.now(UTC)
        )
        s.add(run)
        s.flush()
        return run.id


# ---------------------------------------------------------------- which week


def test_default_week_is_the_week_that_just_ended(factory, monkeypatch):
    seen = {}

    def fake(year, week, **_):
        seen["week"] = (year, week)
        return _run_row(factory, "awaiting_approval")

    monkeypatch.setattr(weekly_loop, "run_weekly", fake)
    monkeypatch.setattr(scheduler, "today_in_tz", lambda *_: date(2026, 12, 21))  # a Monday in ISO week 52
    assert main([], factory=factory) == EXIT_DONE
    assert seen["week"] == (2026, 51)


def test_an_explicit_week_is_used_as_given(factory, monkeypatch):
    seen = {}
    monkeypatch.setattr(
        weekly_loop, "run_weekly", lambda y, w, **_: seen.setdefault("week", (y, w)) and _run_row(factory, "completed")
    )
    assert main(["--year", "2026", "--week", "49"], factory=factory) == EXIT_DONE
    assert seen["week"] == (2026, 49)


def test_a_week_that_does_not_exist_is_refused_before_anything_runs(factory, monkeypatch, capsys):
    monkeypatch.setattr(weekly_loop, "run_weekly", lambda *_a, **_k: pytest.fail("must not run"))
    assert main(["--year", "2026", "--week", "60"], factory=factory) == EXIT_FAILED
    assert "not a valid ISO week" in capsys.readouterr().err


def test_year_without_week_is_refused(factory):
    with pytest.raises(SystemExit):
        main(["--year", "2026"], factory=factory)


# ---------------------------------------------------------------- exit codes


@pytest.mark.parametrize(
    ("status", "reason", "code"),
    [
        ("awaiting_approval", None, EXIT_DONE),
        ("completed", None, EXIT_DONE),
        ("needs_attention", "model providers are rate limited at step confusion", EXIT_ATTENTION),
        ("failed", "error in step pulse", EXIT_FAILED),
    ],
)
def test_each_run_outcome_has_its_own_exit_code(factory, monkeypatch, capsys, status, reason, code):
    rid = _run_row(factory, status, reason)
    monkeypatch.setattr(weekly_loop, "run_weekly", lambda *_a, **_k: rid)
    assert main(["--year", "2026", "--week", "49"], factory=factory) == code
    out = capsys.readouterr().out
    assert "2026-W49" in out and status in out and (reason is None or reason in out)


def test_a_week_already_running_elsewhere_is_not_a_failure(factory, monkeypatch, capsys):
    monkeypatch.setattr(weekly_loop, "run_weekly", lambda *_a, **_k: -1)
    assert main(["--year", "2026", "--week", "49"], factory=factory) == EXIT_DONE
    assert "already running elsewhere" in capsys.readouterr().out


def test_a_crash_exits_1_and_prints_only_the_error_type(factory, monkeypatch, capsys):
    def boom(*_a, **_k):
        raise RuntimeError("review text that must never be printed")

    monkeypatch.setattr(weekly_loop, "run_weekly", boom)
    assert main(["--year", "2026", "--week", "49"], factory=factory) == EXIT_FAILED
    err = capsys.readouterr().err
    assert "RuntimeError" in err and "review text" not in err


# ---------------------------------------------------------------- the real loop, end to end


def _go(factory, store, allowlist):
    return main(["--year", "2026", "--week", "49"], factory=factory, store=store, allowlist=allowlist)


def test_a_scheduled_run_produces_the_pulse_and_waits_for_an_approver(factory, store, allowlist, script, csv_path):
    write_csv(csv_path, reviews(30))
    assert _go(factory, store, allowlist) == EXIT_DONE
    with factory() as s:
        run = s.scalars(select(WeeklyRun)).one()
        assert (run.status, run.revision) == ("awaiting_approval", 1)
        actions = s.scalars(select(PendingAction)).all()
        assert len(actions) == 4 and {a.status for a in actions} == {"awaiting_approval"}  # nothing was approved or sent


def test_running_it_again_the_same_week_does_nothing_more(factory, store, allowlist, script, csv_path):
    write_csv(csv_path, reviews(30))
    assert _go(factory, store, allowlist) == EXIT_DONE
    calls = len(script.calls)
    assert _go(factory, store, allowlist) == EXIT_DONE
    assert len(script.calls) == calls  # no model call the second time
    with factory() as s:
        assert s.scalar(select(func.count()).select_from(WeeklyRun)) == 1
        assert s.scalar(select(func.count()).select_from(PendingAction)) == 4
        assert s.scalar(select(func.count()).select_from(Review)) == 120


def test_rate_limited_models_exit_2_and_the_next_run_resumes(
    factory, store, allowlist, script, csv_path, monkeypatch, capsys
):
    write_csv(csv_path, reviews(30))
    real = weekly_loop.STEP_FUNCS["confusion"]

    def limited(*_a, **_k):
        raise LLMUnavailable("groq rate limited, quota resets in 864s")

    monkeypatch.setitem(weekly_loop.STEP_FUNCS, "confusion", limited)
    assert _go(factory, store, allowlist) == EXIT_ATTENTION
    assert "rate limited" in capsys.readouterr().out
    monkeypatch.setitem(weekly_loop.STEP_FUNCS, "confusion", real)  # the quota is back
    assert _go(factory, store, allowlist) == EXIT_DONE
    with factory() as s:
        run = s.scalars(select(WeeklyRun)).one()  # the same run was resumed, not a second one started
        assert run.status == "awaiting_approval"
