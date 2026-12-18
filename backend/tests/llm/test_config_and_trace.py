"""A missing LLM key is a clear configuration error; a dead database must not stall every LLM call."""

import pytest
from sqlalchemy.exc import OperationalError

from app.llm import client as llm_client
from app.llm import trace
from app.settings import settings


def test_no_key_anywhere_raises_a_clear_error_not_a_bare_typeerror(monkeypatch):
    monkeypatch.setattr(llm_client, "_client", None)
    monkeypatch.setattr(settings, "anthropic_api_key", "")
    for var in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        monkeypatch.delenv(var, raising=False)
    with pytest.raises(llm_client.LLMNotConfigured, match="GROQ_API_KEY or GEMINI_API_KEY"):
        llm_client.get_client()


def test_trace_writes_are_skipped_for_a_while_after_a_connection_failure(monkeypatch):
    calls = []

    def dead_factory():
        calls.append(1)
        raise OperationalError("connect", {}, Exception("db down"))

    monkeypatch.setattr(trace, "_skip_until", 0.0)
    for _ in range(3):
        trace.write_trace(("question", 1), agent="a", step=0, resp=None, latency_ms=1, factory=dead_factory)
    assert len(calls) == 1  # the second and third calls did not wait for the database
    monkeypatch.setattr(trace, "_skip_until", 0.0)
