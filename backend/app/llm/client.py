"""The single choke point for every Claude call (impl 8, arch 16).

 - re-scans every outbound prompt for PII (third line of defence) and every output before it is used,
 - always sets `effort` explicitly (thinking is always on for this model; never send `thinking: disabled`),
 - opts into server-side refusal fallbacks, raises typed errors on refusal / truncation,
 - validates structured output against a strict Pydantic schema, writes traces (IDs and counts only).
No forced `tool_choice`, no assistant prefill (both are 400s on this model).
"""

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, TypeVar

from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.privacy.detectors import find_pii
from app.privacy.normalize import normalize
from app.privacy.types import PIILeakError, assert_clean
from app.settings import settings

from .recording import record_request
from .schemas import StrictModel, strict_schema
from .trace import write_trace

T = TypeVar("T", bound=BaseModel)
Effort = Literal["low", "medium", "high", "xhigh", "max"]
FALLBACK_BETA = "server-side-fallback-2026-07-01"

__all__ = ["LLMRefusal", "LLMTruncated", "LLMOutputInvalid", "StrictModel", "structured", "agent_turn", "set_client"]


class LLMRefusal(Exception):
    """stop_reason == 'refusal' (after server-side fallbacks, if any). Message holds the category only."""


class LLMTruncated(Exception):
    """stop_reason == 'max_tokens': the output is incomplete and must not be used."""


class LLMOutputInvalid(Exception):
    """The model's output did not parse into the requested schema."""


_client: Any = None


def set_client(client: Any) -> None:
    """Tests and the eval harness inject a fake or recording client."""
    global _client
    _client = client


def get_client() -> Any:
    global _client
    if _client is None:
        import anthropic

        key = settings.anthropic_api_key or None  # None: let the SDK resolve ANTHROPIC_API_KEY / `ant auth login`
        _client = anthropic.Anthropic(api_key=key, max_retries=3, timeout=120.0)
    return _client


def _guard_outbound(system: str, messages: list[dict[str, Any]]) -> None:
    blob = system + json.dumps(messages, default=str, ensure_ascii=False)
    if find_pii(normalize(blob)):
        raise PIILeakError("refusing to send PII to the LLM")


def _create(
    *, system: str, messages: list[dict[str, Any]], effort: Effort, tools: list[dict[str, Any]] | None = None,
    output_schema: dict[str, Any] | None = None, max_tokens: int = 16000,
) -> Any:  # fmt: skip
    _guard_outbound(system, messages)
    output_config: dict[str, Any] = {"effort": effort}
    if output_schema:
        output_config["format"] = {"type": "json_schema", "schema": output_schema}
    kwargs: dict[str, Any] = {
        "model": settings.llm_model,
        "max_tokens": max_tokens,
        "betas": [FALLBACK_BETA],
        "fallbacks": "default",  # server-side refusal fallback
        "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        "messages": messages,
        "output_config": output_config,
    }
    if tools:
        kwargs["tools"] = tools
    record_request(kwargs)  # no-op unless APP_ENV=eval
    resp = get_client().beta.messages.create(**kwargs)
    if resp.stop_reason == "refusal":
        details = getattr(resp, "stop_details", None)
        raise LLMRefusal(str(getattr(details, "category", None)))
    if resp.stop_reason == "max_tokens":
        raise LLMTruncated()
    return resp


def _text(resp: Any) -> str:
    return "".join(b.text for b in resp.content if b.type == "text")


def structured[T: BaseModel](
    *, agent: str, subject: tuple[str, int], system: str, user: str, schema: type[T], effort: Effort,
    session: Session | None = None, max_tokens: int = 16000,
) -> T:  # fmt: skip
    t0 = time.monotonic()
    resp = _create(
        system=system, messages=[{"role": "user", "content": user}], effort=effort,
        output_schema=strict_schema(schema), max_tokens=max_tokens,
    )  # fmt: skip
    text = _text(resp)
    assert_clean(text, what=f"{agent} output")  # the model must not emit PII
    try:
        out = schema.model_validate_json(text)
    except ValidationError as exc:
        raise LLMOutputInvalid(f"{agent}: output does not match {schema.__name__}") from exc
    write_trace(
        subject, agent=agent, step=0, resp=resp, latency_ms=int((time.monotonic() - t0) * 1000), session=session
    )
    return out


@dataclass
class AgentResult:
    text: str
    steps: int
    tool_calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    stopped_by: Literal["end_turn", "max_steps"] = "end_turn"


def agent_turn(
    *, agent: str, subject: tuple[str, int], system: str, user: str, tools: list[dict[str, Any]],
    handlers: dict[str, Callable[[dict[str, Any]], str]], effort: Effort, max_steps: int = 6,
    session: Session | None = None, output_schema: type[BaseModel] | None = None,
) -> AgentResult:  # fmt: skip
    """Manual tool loop. Tool results are re-scanned on the way back to the model like any other prompt text."""
    messages: list[dict[str, Any]] = [{"role": "user", "content": user}]
    calls: list[tuple[str, dict[str, Any]]] = []
    for step in range(max_steps):
        t0 = time.monotonic()
        resp = _create(
            system=system, messages=messages, effort=effort, tools=tools,
            output_schema=strict_schema(output_schema) if output_schema else None,
        )  # fmt: skip
        uses = [b for b in resp.content if b.type == "tool_use"]
        write_trace(
            subject, agent=agent, step=step, resp=resp, latency_ms=int((time.monotonic() - t0) * 1000),
            tool=",".join(b.name for b in uses) or None, session=session,
        )  # fmt: skip
        if resp.stop_reason != "tool_use" or not uses:
            text = _text(resp)
            assert_clean(text, what=f"{agent} output")
            return AgentResult(text, step + 1, calls)
        messages.append(
            {"role": "assistant", "content": [b.model_dump() if hasattr(b, "model_dump") else b for b in resp.content]}
        )
        results = []
        for b in uses:  # all tool_result blocks go back in ONE user message
            calls.append((b.name, dict(b.input)))
            handler = handlers.get(b.name)
            if handler is None:
                results.append(
                    {"type": "tool_result", "tool_use_id": b.id, "content": "unknown tool", "is_error": True}
                )
                continue
            try:
                results.append({"type": "tool_result", "tool_use_id": b.id, "content": handler(dict(b.input))})
            except Exception as exc:  # noqa: BLE001 - report to the model, never crash the loop
                results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": b.id,
                        "content": f"tool error: {type(exc).__name__}",
                        "is_error": True,
                    }
                )
        messages.append({"role": "user", "content": results})
    return AgentResult("", max_steps, calls, stopped_by="max_steps")
