"""Gemini / Groq support: request translation, tool loop, free-tier limits, fallback routing (mock HTTP, no keys)."""

import json

import httpx
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.agents.weekly.steps import ExplainerDraft
from app.db.base import Base
from app.db.models import AgentTrace
from app.llm import client as llm
from app.llm import providers, routing
from app.llm.client import LLMOutputInvalid, LLMRefusal, LLMTruncated, LLMUnavailable, StrictModel
from app.llm.schemas import strict_schema
from app.privacy.types import PIILeakError
from app.settings import settings


class Out(StrictModel):
    intent: str
    topic: str | None


def chat(content="", *, finish="stop", tool_calls=None, usage=(11, 7)):
    msg = {"role": "assistant", "content": content}
    if tool_calls:
        msg["tool_calls"] = tool_calls
    return {"id": "chatcmpl-1", "choices": [{"index": 0, "message": msg, "finish_reason": finish}],
            "usage": {"prompt_tokens": usage[0], "completion_tokens": usage[1]}}  # fmt: skip


def fn_call(name, args, cid="call_1", **extra):
    return {"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}, **extra}


class Net:
    """Scripted HTTP server: each entry is a dict (200 body) or an httpx.Response / exception factory."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        r = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(r, httpx.Response):
            return r
        return httpx.Response(200, json=r, headers={"x-request-id": "req_net"})

    def body(self, i=-1):
        return json.loads(self.requests[i].content)


@pytest.fixture(autouse=True)
def env(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    session = sessionmaker(engine, expire_on_commit=False)()
    monkeypatch.setattr("app.llm.trace.make_session_factory", lambda *_: lambda: session)
    monkeypatch.setattr(settings, "gemini_api_key", "g-key")
    monkeypatch.setattr(settings, "groq_api_key", "q-key")
    monkeypatch.setattr(settings, "anthropic_api_key", "")
    monkeypatch.setattr(settings, "llm_provider", "auto")
    monkeypatch.setattr(settings, "llm_routes", {})
    monkeypatch.setattr(settings, "gemini_rpm", 0)
    monkeypatch.setattr(settings, "groq_rpm", 0)
    sleeps: list[float] = []
    monkeypatch.setattr(providers, "_sleep", sleeps.append)
    providers.reset_state()
    llm.set_client(None)
    yield session, sleeps
    providers.set_transport(None)
    providers.reset_state()
    session.close()


def serve(*replies) -> Net:
    net = Net(*replies)
    providers.set_transport(httpx.MockTransport(net))
    return net


def call(agent="rag", **kw):
    base = dict(agent=agent, subject=("question", 1), system="SYS", user="What is exit load?", schema=Out, effort="low")
    return llm.structured(**{**base, **kw})


# ------------------------------------------------------------------------------------------------------ routing
def test_default_routes_split_agents_across_the_two_providers():
    assert [r.provider for r in routing.routes_for("orchestrator")] == ["groq", "gemini"]
    assert routing.routes_for("orchestrator")[0].model == settings.groq_fast_model
    assert routing.routes_for("reviewer")[0].model == settings.groq_model
    assert [r.provider for r in routing.routes_for("rag")] == ["gemini", "groq"]  # reviewer is a different model family


def test_single_key_means_every_agent_uses_it(monkeypatch):
    monkeypatch.setattr(settings, "groq_api_key", "")
    assert [r.label for r in routing.routes_for("orchestrator")] == [f"gemini:{settings.gemini_model}"]


def test_anthropic_key_is_never_a_silent_fallback_next_to_free_providers(monkeypatch):
    monkeypatch.setattr(settings, "anthropic_api_key", "a-key")
    assert all(r.provider != "anthropic" for r in routing.routes_for("rag"))
    monkeypatch.setattr(settings, "llm_routes", {"rag": ["gemini:x", "anthropic:claude-sonnet-5-5"]})
    assert routing.routes_for("rag")[-1].provider == "anthropic"  # explicit opt-in still works


def test_no_keys_falls_back_to_anthropic(monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(settings, "groq_api_key", "")
    assert routing.routes_for("rag")[0].provider == "anthropic"


def test_explicit_route_override_and_validation(monkeypatch):
    monkeypatch.setattr(settings, "llm_routes", {"rag": ["groq:llama-3.3-70b-versatile"]})
    assert routing.routes_for("rag")[0].label == "groq:llama-3.3-70b-versatile"
    with pytest.raises(ValueError):
        routing.parse_route("openai:gpt-5")


# --------------------------------------------------------------------------------------------- structured output
def test_gemini_structured_request_shape_and_trace(env):
    session, _ = env
    net = serve(chat('{"intent":"factual","topic":null}'))
    out = call(session=session)
    assert out == Out(intent="factual", topic=None)
    req = net.requests[0]
    assert str(req.url) == "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    assert req.headers["authorization"] == "Bearer g-key"
    body = net.body()
    assert body["model"] == settings.gemini_model and body["reasoning_effort"] == "low"
    assert body["max_tokens"] == 16000 + 1500  # thinking tokens count against the cap, so headroom is added
    assert body["response_format"]["type"] == "json_schema"
    assert "tools" not in body and "betas" not in body and "fallbacks" not in body
    sysmsg = body["messages"][0]
    assert sysmsg["role"] == "system" and sysmsg["content"].startswith("SYS") and "JSON Schema" in sysmsg["content"]
    schema = body["response_format"]["json_schema"]["schema"]
    assert "additionalProperties" not in json.dumps(schema)  # Gemini's schema dialect
    assert schema["properties"]["topic"] == {"type": "string", "nullable": True}
    t = session.scalars(select(AgentTrace)).one()
    assert (t.tokens_in, t.tokens_out, t.request_id) == (11, 7, "req_net")
    assert t.result_summary == {"route": f"gemini:{settings.gemini_model}"}


def test_groq_route_uses_max_completion_tokens_and_its_own_key():
    net = serve(chat('{"intent":"factual","topic":"nav"}'))
    call(agent="orchestrator")
    assert str(net.requests[0].url).startswith("https://api.groq.com/openai/v1/")
    assert net.requests[0].headers["authorization"] == "Bearer q-key"
    body = net.body()
    assert "max_completion_tokens" in body and "max_tokens" not in body
    assert body["model"] == settings.groq_fast_model and body["reasoning_effort"] == "low"


def test_fenced_or_chatty_json_is_still_parsed():
    serve(chat('Sure! Here it is:\n```json\n{"intent":"factual","topic":"nav"}\n```'))
    assert call().topic == "nav"


def test_invalid_json_gets_one_repair_turn_then_a_typed_error():
    net = serve(chat('{"intent":"factual"}'), chat('{"intent":"factual","topic":"nav"}'))
    assert call().topic == "nav"
    repair = net.body(1)["messages"][-1]["content"]
    assert "topic" in repair and "factual" not in repair.split("(", 1)[1]  # field paths only, never model output
    serve(chat("not json"), chat("still not json"))
    with pytest.raises(LLMOutputInvalid):
        call()


def test_response_format_is_degraded_when_a_model_rejects_it():
    bad = httpx.Response(400, json={"error": {"message": "response_format json_schema is not supported", "code": "x"}})
    net = serve(bad, chat('{"intent":"factual","topic":"nav"}'))
    assert call().intent == "factual"
    assert (
        net.body(0)["response_format"]["type"] == "json_schema"
        and net.body(1)["response_format"]["type"] == "json_object"
    )
    net2 = serve(chat('{"intent":"factual","topic":"nav"}'))  # remembered: no more doomed json_schema attempts
    call()
    assert net2.body()["response_format"]["type"] == "json_object"


def test_truncation_and_content_filter_are_typed_errors():
    serve(chat('{"intent":"fa', finish="length"))
    with pytest.raises(LLMTruncated):
        call()
    serve(chat("", finish="content_filter"))
    with pytest.raises(LLMRefusal):
        call()
    serve({"id": "x", "choices": []})  # Gemini safety block: no candidate at all
    with pytest.raises(LLMRefusal):
        call()


def test_pii_never_reaches_the_network():
    net = serve(chat("{}"))
    with pytest.raises(PIILeakError):
        call(user="my PAN is ABCDE1234F")
    assert net.requests == []


# ----------------------------------------------------------------------------------------------------- tool loop
def test_tool_loop_translates_both_directions(env):
    session, _ = env
    net = serve(
        chat(
            finish="stop",
            tool_calls=[fn_call("search", {"q": "exit load"}, "c1", extra_content={"google": {"sig": "S"}})],
        ),
        chat("done"),
    )  # Gemini reports finish_reason "stop" even when it called a tool
    res = llm.agent_turn(
        agent="rag", subject=("question", 2), system="S", user="q",
        tools=[{"name": "search", "description": "d", "strict": True, "input_schema": {
            "type": "object", "additionalProperties": False, "required": ["q", "s"],
            "properties": {"q": {"type": "string"}, "s": {"type": ["string", "null"]}}}}],
        handlers={"search": lambda a: "chunk text"}, effort="medium", session=session,
    )  # fmt: skip
    assert res.text == "done" and res.steps == 2 and res.tool_calls == [("search", {"q": "exit load"})]
    first = net.body(0)
    fn = first["tools"][0]["function"]
    assert fn["name"] == "search" and fn["parameters"]["properties"]["s"] == {"type": "string", "nullable": True}
    assert "response_format" not in first  # tools and a response schema are never combined
    second = net.body(1)["messages"]
    assistant = next(m for m in second if m["role"] == "assistant")
    assert assistant["tool_calls"][0]["function"]["arguments"] == '{"q": "exit load"}'
    assert assistant["tool_calls"][0]["extra_content"] == {"google": {"sig": "S"}}  # Gemini 3 thought signature kept
    tool_msg = second[-1]
    cid = assistant["tool_calls"][0]["id"]  # our id, not the provider's
    assert tool_msg == {"role": "tool", "tool_call_id": cid, "name": "search", "content": "chunk text"}


def test_opaque_thought_signature_does_not_trip_the_pii_guard():
    """Regression: a long digit-heavy signature echoed back with the tool call was flagged as an OTP / phone number."""
    sig = {"google": {"thought_signature": "Cj0B" + "9876543210123456789012345678901234567890" * 3 + "AB=="}}
    serve(chat(tool_calls=[fn_call("s", {}, "c1", extra_content=sig)]), chat("done"))
    res = llm.agent_turn(agent="rag", subject=("question", 5), system="S", user="q", tools=[{"name": "s"}],
                         handlers={"s": lambda a: "ok"}, effort="low")  # fmt: skip
    assert res.text == "done"


def test_agent_turn_with_schema_puts_the_schema_in_the_prompt_only():
    net = serve(chat('{"intent":"factual","topic":"x"}'))
    res = llm.agent_turn(
        agent="rag", subject=("question", 3), system="S", user="q", tools=[{"name": "t", "input_schema": {}}],
        handlers={}, effort="low", output_schema=Out,
    )  # fmt: skip
    assert json.loads(res.text)["intent"] == "factual"
    body = net.body()
    assert "response_format" not in body and "final message" in body["messages"][0]["content"]


def test_tool_result_with_pii_is_blocked_before_the_next_http_call():
    net = serve(chat(tool_calls=[fn_call("s", {})]), chat("x"))
    with pytest.raises(PIILeakError):
        llm.agent_turn(agent="rag", subject=("question", 4), system="S", user="q", tools=[{"name": "s"}],
                       handlers={"s": lambda a: "contact ABCDE1234F"}, effort="low")  # fmt: skip
    assert len(net.requests) == 1


# -------------------------------------------------------------------------------------------- limits and fallback
def test_short_429_waits_for_retry_after_then_succeeds(env):
    _, sleeps = env
    net = serve(httpx.Response(429, headers={"retry-after": "3"}, json={"error": {"message": "slow down"}}),
                chat('{"intent":"factual","topic":"nav"}'))  # fmt: skip
    assert call().intent == "factual"
    assert len(net.requests) == 2 and sleeps == [3.0]


def test_long_quota_reset_falls_through_to_the_next_provider_and_sets_a_cooldown():
    quota = httpx.Response(429, json={"error": {"message": "Rate limit reached. Please try again in 1m30s."}})
    net = serve(quota, chat('{"intent":"factual","topic":"nav"}'))
    assert call(agent="orchestrator").intent == "factual"  # groq first, then gemini
    assert [str(r.url).split("/")[2] for r in net.requests] == ["api.groq.com", "generativelanguage.googleapis.com"]
    assert 80 < providers.cooldown_remaining("groq") <= 90
    net2 = serve(chat('{"intent":"factual","topic":"nav"}'))  # the next call skips the cooling provider entirely
    call(agent="orchestrator")
    assert [str(r.url).split("/")[2] for r in net2.requests] == ["generativelanguage.googleapis.com"]


def test_rejected_key_and_server_errors_fall_through():
    net = serve(httpx.Response(401, json={"error": {"message": "bad key"}}), chat('{"intent":"factual","topic":"n"}'))
    assert call(agent="reviewer").intent == "factual"
    assert len(net.requests) == 2


def test_tool_use_failed_on_groq_moves_to_gemini():
    broken = httpx.Response(400, json={"error": {"code": "tool_use_failed", "message": "failed_generation: SECRET"}})
    serve(broken, chat('{"intent":"factual","topic":"n"}'))
    assert call(agent="orchestrator").intent == "factual"


def test_all_providers_failing_raises_llm_unavailable_without_leaking_bodies():
    serve(httpx.Response(503, text="upstream down"))
    with pytest.raises(LLMUnavailable) as e:
        call()
    assert "gemini" in str(e.value) and "groq" in str(e.value) and "upstream down" not in str(e.value)


def test_request_limiter_blocks_instead_of_hitting_429(monkeypatch, env):
    _, sleeps = env
    clock = [0.0]
    monkeypatch.setattr(providers, "_now", lambda: clock[0])
    monkeypatch.setattr(providers, "_sleep", lambda s: (sleeps.append(s), clock.__setitem__(0, clock[0] + s)))
    monkeypatch.setattr(settings, "gemini_rpm", 2)
    serve(chat('{"intent":"factual","topic":"n"}'))
    for _ in range(3):
        call()
    assert len(sleeps) == 1 and sleeps[0] == pytest.approx(60.0)  # third call waits for the window to slide


# --------------------------------------------------------------------------------------------------- schema fixes
def test_field_named_like_a_schema_keyword_survives_strict_schema():
    """Regression: `title` (a field of ExplainerDraft) used to be stripped as if it were the JSON-Schema keyword."""
    s = strict_schema(ExplainerDraft)
    assert "title" in s["properties"] and s["required"] == ["title", "bullets"]
    for provider in (True, False):
        cleaned = providers.clean_schema(s, gemini=provider)
        assert "title" in cleaned["properties"]
        assert cleaned["properties"]["bullets"]["items"]["properties"]["chunk_id"] == {"type": "string"}  # $ref inlined


def test_numeric_provider_tool_call_ids_are_replaced_so_the_pii_guard_stays_quiet():
    """Regression: Gemini's 20-digit call ids were flagged as account numbers on the second turn."""
    net = serve(chat(tool_calls=[fn_call("s", {}, "call_15110015416382250077")]), chat("done"))
    res = llm.agent_turn(agent="rag", subject=("question", 6), system="S", user="q", tools=[{"name": "s"}],
                         handlers={"s": lambda a: "ok"}, effort="low")  # fmt: skip
    assert res.text == "done"
    assert "15110015416382250077" not in json.dumps(net.body(1))


# ---- Groq rejects a finished JSON answer as a "failed tool call": the answer inside is used, a real bad call is not ----


def _use_groq_only(monkeypatch):
    monkeypatch.setattr(settings, "llm_routes", {"rag": ["groq:openai/gpt-oss-120b"]})


def _tool_use_failed(generation):
    return httpx.Response(400, json={"error": {"code": "tool_use_failed", "message": "Failed to call a function",
                                                "failed_generation": generation}})  # fmt: skip


def test_a_finished_json_answer_rejected_as_a_tool_call_is_recovered(monkeypatch):
    _use_groq_only(monkeypatch)
    net = serve(_tool_use_failed('{"intent":"factual","topic":"x"}'))
    res = llm.agent_turn(
        agent="rag", subject=("question", 31), system="S", user="q", tools=[{"name": "t", "input_schema": {}}],
        handlers={}, effort="low", output_schema=Out,
    )  # fmt: skip
    assert json.loads(res.text) == {"intent": "factual", "topic": "x"}
    assert len(net.requests) == 1  # no fallback call was needed


def test_a_malformed_tool_call_is_not_mistaken_for_an_answer(monkeypatch):
    _use_groq_only(monkeypatch)
    serve(_tool_use_failed('<function=search_corpus>{"query":"exit load"}</function>'))
    with pytest.raises(LLMUnavailable):
        llm.agent_turn(
            agent="rag", subject=("question", 32), system="S", user="q", tools=[{"name": "t", "input_schema": {}}],
            handlers={}, effort="low", output_schema=Out,
        )  # fmt: skip


def test_tool_arguments_missing_the_required_fields_are_not_an_answer(monkeypatch):
    _use_groq_only(monkeypatch)
    serve(_tool_use_failed('{"query":"exit load"}'))  # JSON, but not the answer schema
    with pytest.raises(LLMUnavailable):
        llm.agent_turn(
            agent="rag", subject=("question", 33), system="S", user="q", tools=[{"name": "t", "input_schema": {}}],
            handlers={}, effort="low", output_schema=Out,
        )  # fmt: skip


def test_a_recovered_answer_still_goes_through_the_pii_scan(monkeypatch):
    _use_groq_only(monkeypatch)
    serve(_tool_use_failed('{"intent":"factual","topic":"call 9876543210 now"}'))
    with pytest.raises(PIILeakError):
        llm.agent_turn(
            agent="rag", subject=("question", 34), system="S", user="q", tools=[{"name": "t", "input_schema": {}}],
            handlers={}, effort="low", output_schema=Out,
        )  # fmt: skip


def test_an_answer_wrapped_as_a_call_to_a_json_pseudo_tool_is_unwrapped(monkeypatch):
    _use_groq_only(monkeypatch)
    wrapped = json.dumps({"name": "json", "arguments": {"intent": "factual", "topic": "x"}}, indent=2)
    serve(_tool_use_failed(wrapped))
    res = llm.agent_turn(
        agent="rag", subject=("question", 35), system="S", user="q", tools=[{"name": "t", "input_schema": {}}],
        handlers={}, effort="low", output_schema=Out,
    )  # fmt: skip
    assert json.loads(res.text) == {"intent": "factual", "topic": "x"}


def test_a_wrapped_call_to_a_real_declared_tool_is_not_an_answer(monkeypatch):
    _use_groq_only(monkeypatch)
    serve(_tool_use_failed(json.dumps({"name": "t", "arguments": {"intent": "factual", "topic": "x"}})))
    with pytest.raises(LLMUnavailable):
        llm.agent_turn(
            agent="rag", subject=("question", 36), system="S", user="q", tools=[{"name": "t", "input_schema": {}}],
            handlers={}, effort="low", output_schema=Out,
        )  # fmt: skip
