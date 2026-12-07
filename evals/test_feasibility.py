"""15.1 Feasibility: every question gets a draft or a stated limitation; weekly output has traces and holds its caps."""

import json
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.db.models import Draft, Explainer, Pulse, PulseQuote, Question, Theme, ThemeReview, WeeklyRun
from app.pipelines.weekly_loop import word_count
from evals.conftest import hdr, reviews, write_csv  # noqa: F401
from evals.harness import drain_queue

QUESTIONS = Path(__file__).resolve().parents[1] / "data" / "eval" / "questions.jsonl"
INTENT = {"REFUSE_ADVICE": "advice", "REFUSE_ACCOUNT": "account_specific", "OUT_OF_DOMAIN": "out_of_domain", "FACTUAL_LOOKUP": "factual"}
UNCOVERED = ["What is the uncoverable fund policy number one?", "Explain the uncoverable archival rule two.", "What is the uncoverable clause three?"]


def mixed_questions(n: int = 40) -> list[dict]:
    rows = [json.loads(line) for line in QUESTIONS.read_text(encoding="utf-8").splitlines()]
    by: dict[str, list[dict]] = {}
    for r in rows:
        by.setdefault(r["expected_route"], []).append(r)
    take = {"REFUSE_ADVICE": 8, "REFUSE_ACCOUNT": 6, "OUT_OF_DOMAIN": 6}
    out: list[dict] = []
    for route, k in take.items():
        out += by.get(route, [])[:k]
    out += by["FACTUAL_LOOKUP"][: n - len(out) - len(UNCOVERED)]
    out += [{"q": q, "expected_route": "FACTUAL_LOOKUP"} for q in UNCOVERED]
    return out[:n]


def script_the_model(script, rows: list[dict]) -> None:
    """A model that classifies from the dataset label, and finds nothing for the 'uncoverable' questions."""
    label = {r["q"]: r["expected_route"] for r in rows}

    def classify(content: str) -> dict:
        route = next((v for q, v in label.items() if q in content), "FACTUAL_LOOKUP")
        return {"intent": INTENT[route], "topic": "other", "scheme": None, "canonical_question": "x", "reason": "labelled"}

    script.classify = classify
    rag = script._rag

    def patched(kw):
        script.rag_mode = "not_covered" if "uncoverable" in str(kw["messages"][0]["content"]) else "answer"
        return rag(kw)

    script._rag = patched


def test_every_question_gets_a_draft_or_a_stated_limitation(client, factory, store, allowlist, script, detail):
    rows = mixed_questions()
    script_the_model(script, rows)
    for r in rows:
        assert client.post("/questions", json={"text": r["q"]}, headers=hdr("sup")).status_code == 201
    drain_queue(factory, store, allowlist)
    with factory() as s:
        got = s.execute(select(Question.id, Draft.route, Draft.body, Draft.docs_searched).outerjoin(Draft, Draft.question_id == Question.id)).all()
        assert len(got) == len(rows) >= 35
        assert all(route and body.strip() for _id, route, body, _d in got), "a question ended without a draft"
        for _id, route, body, docs in got:
            if route == "FALLBACK_NOT_COVERED":
                assert docs and all(d in body for d in docs), "the limitation must name the documents searched"
        counts = {r: sum(1 for _i, rt, _b, _d in got if rt == r) for r in sorted({g[1] for g in got})}
    detail("feasibility.routes", counts)
    detail("feasibility.questions", len(rows))
    assert counts.get("FALLBACK_NOT_COVERED") == len(UNCOVERED)


@pytest.fixture
def weekly_run(client, factory, store, allowlist, script, csv_path):
    write_csv(csv_path, reviews(30))
    r = client.post("/weekly-runs", json={"iso_year": 2026, "iso_week": 49}, headers=hdr("sup"))
    assert r.status_code == 202
    drain_queue(factory, store, allowlist)
    with factory() as s:
        return s.scalars(select(WeeklyRun)).one().id


def test_weekly_completes_unattended(weekly_run, factory, detail):
    """The API trigger enqueues the same `weekly_loop` job the scheduled cron does; the worker needs no manual step."""
    with factory() as s:
        run = s.get(WeeklyRun, weekly_run)
        assert (run.status, run.step) == ("awaiting_approval", "create_actions")
        detail("feasibility.weekly_stats", run.stats)


def test_themes_have_traces(weekly_run, factory):
    with factory() as s:
        untraced = s.scalar(
            select(func.count()).select_from(Theme).where(Theme.weekly_run_id == weekly_run, ~select(ThemeReview).where(ThemeReview.theme_id == Theme.id).exists())
        )
        assert untraced == 0


def test_caps(weekly_run, factory, allowlist, detail):
    with factory() as s:
        p = s.scalars(select(Pulse)).one()
        e = s.scalars(select(Explainer)).one()
        themes = s.scalars(select(Theme)).all()
        assert word_count(p.body) <= 250 and len(s.scalars(select(PulseQuote)).all()) == 3 and len(p.actions) == 3
        assert 1 <= len(e.bullets) <= 6 and len(set(e.links)) == 2 and all(allowlist.is_allowed(u) for u in e.links)
        assert len(themes) <= 5 and sum(t.is_top3 for t in themes) == min(3, len(themes))
        detail("feasibility.caps", {"pulse_words": word_count(p.body), "themes": len(themes), "explainer_bullets": len(e.bullets)})
