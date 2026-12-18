"""The single choke point for every LLM call (impl 8, arch 16).

 - re-scans every outbound prompt for PII (third line of defence) and every output before it is used,
 - routes each agent to a provider (Groq / Gemini / Anthropic, see routing.py) and falls back to the next one when a
   provider is rate limited or down; the request is built once in the Anthropic shape and translated by providers.py,
 - always sets `effort` explicitly (thinking is always on for Claude; never send `thinking: disabled`),
 - opts into Anthropic's server-side refusal fallbacks, raises typed errors on refusal / truncation,
 - validates structured output against a strict Pydantic schema (one repair retry), writes traces (IDs and counts only).
No forced `tool_choice`, no assistant prefill (both are 400s on Claude).
"""

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, TypeVar

from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.privacy.detectors import find_pii
from app.privacy.normalize import mask_chunk_ids, normalize
from app.privacy.types import PIILeakError, assert_clean
from app.settings import settings

from . import providers
from .recording import record_request
from .routing import ANTHROPIC, Route, routes_for
from .schemas import StrictModel, strict_schema
from .trace import write_trace

log = logging.getLogger("llm")

T = TypeVar("T", bound=BaseModel)
Effort = Literal["low", "medium", "high", "xhigh", "max"]
FALLBACK_BETA = "server-side-fallback-2026-07-01"

__all__ = [
    "LLMRefusal", "LLMTruncated", "LLMOutputInvalid", "LLMUnavailable", "StrictModel", "structured", "agent_turn", "set_client",
]  # fmt: skip


class LLMRefusal(Exception):
    """stop_reason == 'refusal' (after server-side fallbacks, if any). Message holds the category only."""


class LLMTruncated(Exception):
    """stop_reason == 'max_tokens': the output is incomplete and must not be used."""


class LLMOutputInvalid(Exception):
    """The model's output did not parse into the requested schema."""


class LLMUnavailable(Exception):
    """Every configured provider failed (rate limit, outage, rejected key). The job queue retries with backoff."""


class LLMNotConfigured(RuntimeError):
    """No LLM key is set at all. A configuration error, not an outage: retrying cannot fix it."""


_client: Any = None  # the Anthropic SDK client, or a fake injected by tests / the eval harness
_injected = False


def set_client(client: Any) -> None:
    """Tests and the eval harness inject a fake or recording client (Anthropic-shaped; bypasses provider routing)."""
    global _client, _injected
    _client, _injected = client, client is not None


def get_client() -> Any:
    """The Anthropic client (or the injected fake). Gemini and Groq go through providers.complete instead."""
    global _client
    if _client is None:
        import anthropic

        key = settings.anthropic_api_key or None  # None: let the SDK resolve ANTHROPIC_API_KEY / `ant auth login`
        client = anthropic.Anthropic(api_key=key, max_retries=3, timeout=120.0)
        # The SDK only fails at the first request, with a bare TypeError, when it finds no credentials: say so up front.
        if not (client.api_key or client.auth_token):
            raise LLMNotConfigured(
                "No LLM provider is configured: set GROQ_API_KEY or GEMINI_API_KEY (or ANTHROPIC_API_KEY with "
                "LLM_PROVIDER=anthropic) in the worker's environment."
            )
        _client = client
    return _client


def _scannable(node: Any) -> Any:
    """Drop `extra_content` (Gemini's opaque thought signature, sent back verbatim): random base64 is not user text and
    would trip the OTP / phone detectors."""
    if isinstance(node, dict):
        return {k: _scannable(v) for k, v in node.items() if k != "extra_content"}
    if isinstance(node, list):
        return [_scannable(v) for v in node]
    return node


def _free_text(text: str) -> str:
    """The part of a structured reply that can carry personal data: its string values. Numbers in a JSON reply are typed
    fields (row ids such as `"quote_review_ids":[8229,8339,8526]`, counts, ranks), and three comma-joined ids read as a
    12-digit account number to the firewall. Anything that is not valid JSON is scanned whole."""
    try:
        node = json.loads(text)
    except ValueError:
        return text
    out: list[str] = []

    def walk(n: Any) -> None:
        if isinstance(n, str):
            out.append(n)
        elif isinstance(n, dict):
            for v in n.values():
                walk(v)
        elif isinstance(n, list):
            for v in n:
                walk(v)

    walk(node)
    return "\n".join(out)


def _text_parts(node: Any, out: list[str]) -> None:
    """Every string the model will actually read. Strings that are themselves JSON (tool results) are decoded first, so
    the scan sees the same text the corpus pre-filter saw: in a `json.dumps` copy an en dash becomes `\\u2013`, and the
    "2013" in that escape glued itself to a following "30 percent" and read as an OTP."""
    if isinstance(node, str):
        if node.lstrip()[:1] in ("[", "{"):
            try:
                _text_parts(json.loads(node), out)
                return
            except ValueError:
                pass
        out.append(node)
    elif isinstance(node, dict):
        for k, v in node.items():
            if k != "extra_content":  # keys are schema names; Gemini's opaque thought signature is not user text
                _text_parts(v, out)
    elif isinstance(node, list):
        for v in node:
            _text_parts(v, out)


def _guard_outbound(system: str, messages: list[dict[str, Any]]) -> None:
    parts: list[str] = []
    _text_parts(messages, parts)
    # " | " between parts: it is not a digit-run separator, so two neighbouring strings can never join into one number
    blob = " | ".join(mask_chunk_ids(p) for p in [system, *parts])
    if find_pii(normalize(blob)):
        raise PIILeakError("refusing to send PII to the LLM")


# provider error codes that mean "this model failed this once": the next route may well succeed
_RETRYABLE_CODES = {"tool_use_failed", "model_decommissioned", "model_not_found"}


def _ordered(routes: list[Route]) -> list[Route]:
    """Routes whose provider is not cooling down (quota exhausted) first; if all are cooling, try them anyway."""
    live = [r for r in routes if r.provider == ANTHROPIC or providers.cooldown_remaining(r.provider) == 0]
    return live or routes


def _send(route: Route, kwargs: dict[str, Any]) -> Any:
    if route.provider == ANTHROPIC:
        return get_client().beta.messages.create(**{**kwargs, "model": route.model})
    return providers.complete(route.provider, route.model, kwargs)


def _create(
    *, agent: str, system: str, messages: list[dict[str, Any]], effort: Effort, tools: list[dict[str, Any]] | None = None,
    output_schema: dict[str, Any] | None = None, max_tokens: int = 16000,
) -> tuple[Any, Route]:  # fmt: skip
    _guard_outbound(system, messages)
    output_config: dict[str, Any] = {"effort": effort}
    if output_schema:
        output_config["format"] = {"type": "json_schema", "schema": output_schema}
    kwargs: dict[str, Any] = {
        "model": settings.llm_model,
        "max_tokens": max_tokens,
        "betas": [FALLBACK_BETA],
        "fallbacks": "default",  # server-side refusal fallback (Anthropic only; other providers ignore it)
        "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        "messages": messages,
        "output_config": output_config,
    }
    if tools:
        kwargs["tools"] = tools
    record_request(kwargs)  # no-op unless APP_ENV=eval
    routes = _ordered(routes_for(agent, injected_client=_injected))
    failures: list[str] = []
    for i, route in enumerate(routes):
        last = i == len(routes) - 1
        try:
            resp = _send(route, kwargs)
        except providers.ProviderUnavailable as exc:
            failures.append(f"{route.label}: {exc}")
            log.warning("llm_route_failed agent=%s route=%s reason=%s", agent, route.label, exc)
            continue
        except providers.ProviderBadRequest as exc:
            if exc.code not in _RETRYABLE_CODES and last and len(routes) == 1:
                raise LLMUnavailable(f"{route.label}: {exc}") from exc  # misconfiguration: surface it, do not hide it
            failures.append(f"{route.label}: {exc.code or exc}")
            log.warning("llm_route_failed agent=%s route=%s code=%s", agent, route.label, exc.code)
            continue
        except Exception:
            if route.provider == ANTHROPIC and not last:  # the SDK already retried; move on to the next provider
                failures.append(f"{route.label}: SDK error")
                log.warning("llm_route_failed agent=%s route=%s reason=sdk_error", agent, route.label)
                continue
            raise
        if resp.stop_reason == "refusal":
            details = getattr(resp, "stop_details", None)
            raise LLMRefusal(str(getattr(details, "category", None)))
        if resp.stop_reason == "max_tokens":
            raise LLMTruncated()
        return resp, route
    raise LLMUnavailable("; ".join(failures) or "no LLM route configured")


def _text(resp: Any) -> str:
    return "".join(b.text for b in resp.content if b.type == "text")


def _problems(exc: ValidationError) -> str:
    """Field paths and error kinds only: pydantic's own message would quote the model's output."""
    return "; ".join(f"{'.'.join(str(x) for x in e['loc']) or 'root'}: {e['type']}" for e in exc.errors()[:6])


def structured[T: BaseModel](
    *, agent: str, subject: tuple[str, int], system: str, user: str, schema: type[T], effort: Effort,
    session: Session | None = None, max_tokens: int = 16000,
) -> T:  # fmt: skip
    """One structured call. Providers without strict schema decoding sometimes return near-miss JSON, so an invalid
    reply gets ONE repair turn that names the broken fields before LLMOutputInvalid is raised."""
    prompt, failure = user, None
    for attempt in range(2):
        t0 = time.monotonic()
        resp, route = _create(
            agent=agent, system=system, messages=[{"role": "user", "content": prompt}], effort=effort,
            output_schema=strict_schema(schema), max_tokens=max_tokens,
        )  # fmt: skip
        text = _text(resp)
        assert_clean(_free_text(text), what=f"{agent} output", allow_chunk_ids=True)  # the model must not emit PII
        write_trace(
            subject, agent=agent, step=attempt, resp=resp, latency_ms=int((time.monotonic() - t0) * 1000),
            result_summary={"route": route.label}, session=session,
        )  # fmt: skip
        try:
            return schema.model_validate_json(text)
        except ValidationError as exc:
            failure = exc
            prompt = (
                f"{user}\n\nYour previous reply was not valid for the required schema ({_problems(exc)}). "
                "Reply again with ONLY the corrected JSON object."
            )
    raise LLMOutputInvalid(f"{agent}: output does not match {schema.__name__}") from failure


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
        resp, route = _create(
            agent=agent, system=system, messages=messages, effort=effort, tools=tools,
            output_schema=strict_schema(output_schema) if output_schema else None,
        )  # fmt: skip
        uses = [b for b in resp.content if b.type == "tool_use"]
        write_trace(
            subject, agent=agent, step=step, resp=resp, latency_ms=int((time.monotonic() - t0) * 1000),
            tool=",".join(b.name for b in uses) or None, result_summary={"route": route.label}, session=session,
        )  # fmt: skip
        if resp.stop_reason != "tool_use" or not uses:
            text = _text(resp)
            assert_clean(text, what=f"{agent} output", allow_chunk_ids=True)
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
