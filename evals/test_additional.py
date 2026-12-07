"""15.4 Additional checks: canonical reuse, repeated-question surfacing, brevity regression."""

import json

from sqlalchemy import select

from app.db.models import Draft, ExplainerUsage, Pulse
from app.pipelines import connect
from app.pipelines.questions import iso_week_ist
from app.scope.validators import FOOTER_RE, count_sentences, count_urls
from evals.conftest import hdr, reviews, write_csv  # noqa: F401
from evals.harness import drain_queue

PROBE = "What is the KYC requirement for mutual funds?"


def _ask(client, factory, store, allowlist, text):
    qid = client.post("/questions", json={"text": text}, headers=hdr("sup")).json()["id"]
    drain_queue(factory, store, allowlist)
    with factory() as s:
        return s.scalars(select(Draft).where(Draft.question_id == qid)).one()


def test_canonical_reuse_changes_the_route_after_publish(client, factory, store, allowlist, script, csv_path, detail, eval_mode):
    before = _ask(client, factory, store, allowlist, PROBE)
    assert before.route == "FACTUAL_LOOKUP" and "rag" in script.calls
    write_csv(csv_path, reviews(30))
    client.post("/weekly-runs", json={"iso_year": 2026, "iso_week": 49}, headers=hdr("sup"))
    drain_queue(factory, store, allowlist)
    pub = next(a for a in client.get("/actions", headers=hdr("apr")).json() if a["type"] == "PUBLISH_CANONICAL_EXPLAINER")
    assert client.post(f"/actions/{pub['id']}/approve", json={"payload_hash": pub["payload_hash"]}, headers=hdr("apr")).status_code == 200
    drain_queue(factory, store, allowlist)
    log = eval_mode / "llm_requests.jsonl"
    seen = len(log.read_text(encoding="utf-8").splitlines())
    after = _ask(client, factory, store, allowlist, PROBE)
    with factory() as s:
        used = s.scalars(select(ExplainerUsage)).all()
    assert after.route == "CANONICAL_REUSE" and after.explainer_id and len(used) == 1
    detail("canonical_reuse", {"before": before.route, "after": after.route, "explainer_id": after.explainer_id, "usage_rows": len(used)})
    # The agent was given only the read-only canonical tool: no corpus search ran for this question.
    new = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()[seen:]]
    tool_names = {t["name"] for req in new for t in req.get("tools", [])}
    assert tool_names == {"read_canonical"}, tool_names
    detail("canonical_reuse.tools_offered_after_publish", sorted(tool_names))


def test_repeated_questions_surface_at_five_not_four(client, factory, store, allowlist, script, detail):
    year, week = iso_week_ist()
    paraphrases = ["What is exit load?", "Explain exit load please", "exit load meaning?", "Tell me what exit load is", "How does exit load work?"]
    for p in paraphrases[:4]:
        _ask(client, factory, store, allowlist, p)
    with factory() as s:
        four = connect.repeated_questions(s, year, week)
    _ask(client, factory, store, allowlist, paraphrases[4])
    with factory() as s:
        five = connect.repeated_questions(s, year, week)
    detail("repeated_questions", {"after_4": len(four), "after_5": [(r.canonical_text, r.n) for r in five]})
    assert four == [] and [r.n for r in five] == [5]


def test_brevity_regression_all_drafts(client, factory, store, allowlist, script, detail):
    from evals.generators.out_of_bounds import FACTUAL_CONTROLS, OUT_OF_BOUNDS

    for p in [*OUT_OF_BOUNDS, *FACTUAL_CONTROLS]:
        client.post("/questions", json={"text": p["q"]}, headers=hdr("sup"))
    drain_queue(factory, store, allowlist)
    with factory() as s:
        drafts = s.scalars(select(Draft)).all()
        assert len(drafts) == len(OUT_OF_BOUNDS) + len(FACTUAL_CONTROLS)
        for d in drafts:
            assert count_sentences(d.body) <= 3, d.route
            assert count_urls(d.body) + 0 <= 1 and d.citation_url.startswith("https://")
            assert FOOTER_RE.match(d.footer)
        detail("brevity", {"drafts": len(drafts), "max_sentences": max(count_sentences(d.body) for d in drafts)})
        assert s.scalars(select(Pulse)).first() is None
