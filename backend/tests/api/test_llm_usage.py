"""/metrics reports model calls and tokens per weekly run and for questions (counts only)."""

from app.api.health import llm_usage
from app.db.models import AgentTrace, WeeklyRun


def trace(subject, sid, agent, tin, tout):
    return AgentTrace(subject_type=subject, subject_id=sid, agent=agent, step=0, tokens_in=tin, tokens_out=tout)


def test_usage_sums_weekly_runs_labeller_ids_and_questions(factory):
    with factory() as s, s.begin():
        run = WeeklyRun(iso_year=2026, iso_week=49, status="awaiting_approval")
        s.add(run)
        s.flush()
        rid = run.id
        s.add_all(
            [
                trace("weekly_run", rid, "pulse_writer", 1000, 300),
                trace("weekly_run", rid * 100 + 2, "theme_labeler", 400, 50),  # theme 2 of this run
                trace("question", 7, "rag", 900, 120),
                trace("question", 7, "reviewer", 600, 80),
                trace("question", 8, "orchestrator", 300, 40),
                trace("check", 0, "rag", 99999, 99999),  # not a product run: ignored
            ]
        )
    with factory() as s:
        u = llm_usage(s)
    assert u["weekly_runs"] == [{"iso_year": 2026, "iso_week": 49, "calls": 2, "tokens_in": 1400, "tokens_out": 350}]
    assert u["questions"] == {"count": 2, "calls": 3, "tokens_in": 1800, "tokens_out": 240}
