"""Phase 4: the LLM wrapper with a mocked client (impl 8 tests)."""

from types import SimpleNamespace as NS
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.models import AgentTrace
from app.llm import client as llm
from app.llm.client import LLMOutputInvalid, LLMRefusal, LLMTruncated, StrictModel
from app.llm.schemas import strict_schema
from app.privacy.types import PIILeakError


class Out(StrictModel):
    intent: str
    topic: str


def resp(text="", stop="end_turn", content=None, details=None):
    blocks = content if content is not None else [NS(type="text", text=text)]
    return NS(content=blocks, stop_reason=stop, stop_details=details, _request_id="req_1",
              usage=NS(input_tokens=11, output_tokens=7, cache_read_input_tokens=5))  # fmt: skip


@pytest.fixture
def fake():
    m = MagicMock()
    llm.set_client(NS(beta=NS(messages=m)))
    yield m.create
    llm.set_client(None)


@pytest.fixture
def db():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    s = sessionmaker(engine, expire_on_commit=False)()
    yield s
    s.close()


@pytest.fixture(autouse=True)
def _no_real_db(monkeypatch, db):
    """Traces must never reach a real database in unit tests."""
    monkeypatch.setattr("app.llm.trace.make_session_factory", lambda *_: lambda: db)


def call(**kw):
    base = dict(
        agent="orch", subject=("question", 1), system="SYS", user="What is exit load?", schema=Out, effort="low"
    )
    return llm.structured(**{**base, **kw})


def test_pii_in_user_text_raises_before_any_http_call(fake):
    with pytest.raises(PIILeakError):
        call(user="my PAN is ABCDE1234F, what is exit load")
    fake.assert_not_called()


def test_request_shape(fake, db):
    fake.return_value = resp('{"intent":"factual","topic":"exit_load"}')
    out = call(session=db)
    assert out == Out(intent="factual", topic="exit_load")
    kw = fake.call_args.kwargs
    assert kw["output_config"]["effort"] == "low" and kw["output_config"]["format"]["type"] == "json_schema"
    assert "thinking" not in kw and "tool_choice" not in kw  # both are 400s on this model
    assert kw["fallbacks"] == "default" and kw["betas"] == [llm.FALLBACK_BETA]
    assert kw["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert kw["messages"] == [{"role": "user", "content": "What is exit load?"}]  # no assistant prefill


def test_trace_row_has_counts_and_request_id_but_no_text(fake, db):
    fake.return_value = resp('{"intent":"factual","topic":"nav"}')
    call(session=db)
    t = db.scalars(select(AgentTrace)).one()
    assert (t.tokens_in, t.tokens_out, t.cache_read_tokens, t.request_id) == (11, 7, 5, "req_1")
    assert t.agent == "orch" and t.subject_type == "question" and t.subject_id == 1


def test_refusal_and_truncation_are_typed_errors(fake):
    fake.return_value = resp(stop="refusal", details=NS(category="cyber"))
    with pytest.raises(LLMRefusal, match="cyber"):
        call()
    fake.return_value = resp('{"intent":"fact', stop="max_tokens")
    with pytest.raises(LLMTruncated):
        call()


def test_output_with_pii_is_rejected(fake):
    fake.return_value = resp('{"intent":"factual","topic":"call 9876543210 now"}')
    with pytest.raises(PIILeakError):
        call()


def test_schema_mismatch_is_a_typed_error(fake):
    fake.return_value = resp('{"intent":"factual"}')
    with pytest.raises(LLMOutputInvalid):
        call()
    fake.return_value = resp('{"intent":"factual","topic":"x","extra":1}')
    with pytest.raises(LLMOutputInvalid):
        call()


def test_strict_schema_closes_every_object_and_drops_length_keywords():
    class Inner(StrictModel):
        a: str

    class Outer(StrictModel):
        items: list[Inner]
        n: int = 3

    s = strict_schema(Outer)
    assert s["additionalProperties"] is False and s["required"] == ["items", "n"]
    assert s["$defs"]["Inner"]["additionalProperties"] is False
    assert "default" not in str(s) and "title" not in str(s)


def test_agent_turn_runs_tools_and_returns_all_results_in_one_message(fake, db):
    use = lambda i, name: NS(type="tool_use", id=i, name=name, input={"q": "exit load"})  # noqa: E731
    fake.side_effect = [
        resp(stop="tool_use", content=[use("t1", "search"), use("t2", "boom")]),
        resp("Exit load is a fee."),
    ]

    def boom(_):
        raise RuntimeError("secret detail")

    res = llm.agent_turn(
        agent="rag", subject=("question", 2), system="S", user="q", tools=[{"name": "search"}],
        handlers={"search": lambda a: "chunk text", "boom": boom}, effort="medium", session=db,
    )  # fmt: skip
    assert res.text == "Exit load is a fee." and res.steps == 2
    assert [c[0] for c in res.tool_calls] == ["search", "boom"]
    second = fake.call_args_list[1].kwargs["messages"]
    results = second[-1]["content"]
    assert second[-1]["role"] == "user" and len(results) == 2
    assert results[0]["content"] == "chunk text" and results[1]["is_error"] and "secret" not in results[1]["content"]


def test_agent_turn_stops_at_max_steps(fake, db):
    fake.return_value = resp(stop="tool_use", content=[NS(type="tool_use", id="t", name="search", input={})])
    res = llm.agent_turn(agent="rag", subject=("question", 3), system="S", user="q", tools=[],
                         handlers={"search": lambda a: "x"}, effort="low", max_steps=3, session=db)  # fmt: skip
    assert res.stopped_by == "max_steps" and res.steps == 3


def test_tool_results_containing_pii_are_blocked_before_the_next_call(fake, db):
    fake.side_effect = [resp(stop="tool_use", content=[NS(type="tool_use", id="t", name="s", input={})]), resp("x")]
    with pytest.raises(PIILeakError):
        llm.agent_turn(agent="rag", subject=("question", 4), system="S", user="q", tools=[],
                       handlers={"s": lambda a: "contact ABCDE1234F"}, effort="low", session=db)  # fmt: skip


@pytest.mark.live
def test_live_smoke_classification():
    llm.set_client(None)
    out = call(system="Classify the investor question. intent is one of factual/advice. topic is a short slug.")
    assert out.intent in {"factual", "advice"}
