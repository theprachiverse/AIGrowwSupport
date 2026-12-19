"""OpenAI-compatible chat adapter for Gemini and Groq (free-tier friendly).

`client._create` builds ONE canonical, Anthropic-shaped request (system blocks, messages with tool_use / tool_result
blocks, `output_config`). This module translates it to `/chat/completions` and translates the reply back to the
Anthropic shape (`content` blocks, `stop_reason`, `usage`), so agents, traces, tests and evals do not care which
provider answered.

Provider quirks handled here, because both providers' structured-output support varies by model:
 - tools and a response schema are never combined in one request; the schema goes into the system prompt instead and
   the final text is parsed by the caller's Pydantic model (strict, `extra="forbid"`),
 - `response_format` degrades json_schema -> json_object -> none when a model rejects it (and remembers that),
 - free-tier limits: a sliding-window request limiter, `Retry-After` aware backoff, and a per-provider cooldown when
   the quota will not reset soon, so the router can move on to the next provider instead of hanging.
Nothing here logs a request or response body; log lines carry provider, status and error codes only.
"""

import json
import logging
import random
import re
import string
import threading
import time
from collections import deque
from dataclasses import dataclass
from types import SimpleNamespace as NS
from typing import Any

import httpx

from app.settings import settings

log = logging.getLogger("llm.providers")

BASE_URLS = {
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "groq": "https://api.groq.com/openai/v1",
}
ATTEMPTS = 4
MAX_RETRY_WAIT = 20.0  # a longer Retry-After means a quota reset (minutes/hours), not a blip: leave the provider

# Test seams: replaced in unit tests so nothing really sleeps.
_sleep = time.sleep
_now = time.monotonic


class ProviderError(Exception):
    """Base class."""


class ProviderUnavailable(ProviderError):
    """Rate limit, 5xx, timeout, request too large, or a rejected key: the caller should try the next route."""


class ProviderBadRequest(ProviderError):
    """HTTP 400/404/422. `code` is the provider's error code when it gives one (never request or output text)."""

    def __init__(self, message: str, code: str | None = None, generation: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        # Groq `tool_use_failed` only: what the model wrote. Never logged or put in the message; see _recovered_answer.
        self.generation = generation


# --------------------------------------------------------------------------------------------- limits and cooldown
class RateLimiter:
    """Sliding window: at most `rpm` calls in any 60 seconds. Blocks (sleeps) rather than provoking a 429."""

    def __init__(self, rpm: int) -> None:
        self.rpm = rpm
        self._stamps: deque[float] = deque()
        self._lock = threading.Lock()

    def acquire(self) -> None:
        if self.rpm <= 0:
            return
        while True:
            with self._lock:
                now = _now()
                while self._stamps and now - self._stamps[0] >= 60:
                    self._stamps.popleft()
                if len(self._stamps) < self.rpm:
                    self._stamps.append(now)
                    return
                wait = 60 - (now - self._stamps[0])
            _sleep(max(wait, 0.05))


_limiters: dict[str, RateLimiter] = {}
_cooldown_until: dict[str, float] = {}


def _limiter(provider: str) -> RateLimiter:
    if provider not in _limiters:
        _limiters[provider] = RateLimiter(settings.gemini_rpm if provider == "gemini" else settings.groq_rpm)
    return _limiters[provider]


def cooldown_remaining(provider: str) -> float:
    return max(0.0, _cooldown_until.get(provider, 0.0) - _now())


def reset_state() -> None:
    """Tests only."""
    _limiters.clear()
    _cooldown_until.clear()
    _NO_JSON_SCHEMA.clear()


# ------------------------------------------------------------------------------------------------------------ http
_http_client: httpx.Client | None = None
_transport: httpx.BaseTransport | None = None


def set_transport(transport: httpx.BaseTransport | None) -> None:
    """Tests inject `httpx.MockTransport`."""
    global _http_client, _transport
    _transport, _http_client = transport, None


def _http() -> httpx.Client:
    global _http_client
    if _http_client is None:
        _http_client = httpx.Client(timeout=settings.llm_timeout_seconds, transport=_transport)
    return _http_client


def _api_key(provider: str) -> str:
    return settings.gemini_api_key if provider == "gemini" else settings.groq_api_key


# --------------------------------------------------------------------------------------------------- content blocks
@dataclass
class TextBlock:
    text: str
    type: str = "text"

    def model_dump(self) -> dict[str, Any]:
        return {"type": "text", "text": self.text}


@dataclass
class ToolUseBlock:
    id: str
    name: str
    input: dict[str, Any]
    extra_content: Any = None  # Gemini 3 thought signature: must be echoed back with the tool call
    type: str = "tool_use"

    def model_dump(self) -> dict[str, Any]:
        d: dict[str, Any] = {"type": "tool_use", "id": self.id, "name": self.name, "input": self.input}
        if self.extra_content:
            d["extra_content"] = self.extra_content
        return d


def _d(block: Any) -> dict[str, Any]:
    if isinstance(block, dict):
        return block
    if hasattr(block, "model_dump"):
        return dict(block.model_dump())
    return dict(vars(block))


# -------------------------------------------------------------------------------------------------------- schemas
_DROP = {"$defs", "definitions", "title", "default", "examples", "strict"}


def clean_schema(schema: dict[str, Any], *, gemini: bool) -> dict[str, Any]:
    """Gemini accepts an OpenAPI subset: inline $ref, `nullable` instead of null unions, no additionalProperties."""
    defs = {**schema.get("definitions", {}), **schema.get("$defs", {})}

    def walk(n: Any, depth: int = 0) -> Any:
        if isinstance(n, list):
            return [walk(v, depth) for v in n]
        if not isinstance(n, dict):
            return n
        if "$ref" in n and depth < 8:
            return walk(defs.get(n["$ref"].rsplit("/", 1)[-1], {}), depth + 1)
        out: dict[str, Any] = {}
        for k, v in n.items():
            if k in ("properties", "patternProperties") and isinstance(v, dict):  # names are data, not keywords
                out[k] = {name: walk(sub, depth) for name, sub in v.items()}
            elif k in _DROP or (gemini and k == "additionalProperties"):
                continue
            elif k == "type" and isinstance(v, list) and gemini:
                real = [t for t in v if t != "null"]
                out["type"] = real[0] if real else "string"
                if len(real) < len(v):
                    out["nullable"] = True
            elif k == "anyOf" and gemini and isinstance(v, list):
                real = [b for b in v if not (isinstance(b, dict) and b.get("type") == "null")]
                if len(real) == 1 and len(real) < len(v):
                    merged = walk(real[0], depth)
                    merged["nullable"] = True
                    out.update(merged)
                else:
                    out[k] = walk(v, depth)
            else:
                out[k] = walk(v, depth)
        return out

    return walk({k: v for k, v in schema.items() if k not in ("$defs", "definitions")})


# ------------------------------------------------------------------------------------------ request translation
_REASONING_HEADROOM = {"gemini": {"low": 1500, "medium": 9000}, "groq": {"low": 1500, "medium": 3000, "high": 6000}}


def supports_reasoning_effort(provider: str, model: str) -> bool:
    if provider == "gemini":
        return "gemini-2.5" in model or "gemini-3" in model
    return provider == "groq" and model.startswith("openai/gpt-oss")


def reasoning_effort(provider: str, effort: str) -> str:
    """Anthropic efforts -> provider efforts. Gemini's `high` thinks for ~25k tokens, which free quotas cannot afford
    for classification or grounded extraction, so it is capped at `medium`."""
    if provider == "gemini":
        return {"low": "low", "medium": "low"}.get(effort, "medium")
    return {"low": "low", "medium": "medium"}.get(effort, "high")


def _system_text(kw: dict[str, Any], schema: dict[str, Any] | None, has_tools: bool) -> str:
    system = kw.get("system", "")
    text = system if isinstance(system, str) else "\n\n".join(_d(b).get("text", "") for b in system)
    if schema:
        when = "When you have finished using tools, your final message" if has_tools else "Your reply"
        text += (
            f"\n\nOUTPUT FORMAT\n{when} must be ONLY one JSON object that validates against this JSON Schema. "
            "No markdown fences, no commentary before or after, no extra keys.\n"
            + json.dumps(schema, separators=(",", ":"), ensure_ascii=False)
        )
    return text


def to_openai_messages(system_text: str, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = [{"role": "system", "content": system_text}]
    tool_names: dict[str, str] = {}
    for m in messages:
        role, content = m["role"], m["content"]
        if isinstance(content, str):
            out.append({"role": role, "content": content})
            continue
        blocks = [_d(b) for b in content]
        if role == "assistant":
            text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
            calls = []
            for b in blocks:
                if b.get("type") != "tool_use":
                    continue
                tool_names[b["id"]] = b["name"]
                call: dict[str, Any] = {
                    "id": b["id"], "type": "function",
                    "function": {"name": b["name"], "arguments": json.dumps(b.get("input") or {}, ensure_ascii=False)},
                }  # fmt: skip
                if b.get("extra_content"):
                    call["extra_content"] = b["extra_content"]
                calls.append(call)
            msg: dict[str, Any] = {"role": "assistant", "content": text}
            if calls:
                msg["tool_calls"] = calls
            out.append(msg)
        else:
            for b in blocks:
                if b.get("type") == "tool_result":
                    body = b.get("content", "")
                    out.append({
                        "role": "tool", "tool_call_id": b["tool_use_id"],
                        "name": tool_names.get(b["tool_use_id"], "tool"),
                        "content": body if isinstance(body, str) else json.dumps(body, ensure_ascii=False),
                    })  # fmt: skip
                elif b.get("type") == "text":
                    out.append({"role": "user", "content": b["text"]})
    return out


def to_openai_tools(tools: list[dict[str, Any]], *, gemini: bool) -> list[dict[str, Any]]:
    return [
        {"type": "function", "function": {
            "name": t["name"], "description": t.get("description", ""),
            "parameters": clean_schema(t.get("input_schema") or {"type": "object", "properties": {}}, gemini=gemini),
        }}
        for t in tools
    ]  # fmt: skip


_NO_JSON_SCHEMA: set[tuple[str, str]] = set()  # (provider, model) pairs that rejected response_format=json_schema


def build_body(provider: str, model: str, kw: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Returns (request body, schema the reply must satisfy or None)."""
    cfg = kw.get("output_config") or {}
    schema = (cfg.get("format") or {}).get("schema")
    tools = kw.get("tools")
    gemini = provider == "gemini"
    body: dict[str, Any] = {
        "model": model,
        "messages": to_openai_messages(_system_text(kw, schema, bool(tools)), kw["messages"]),
    }
    effort = cfg.get("effort", "medium")
    headroom = 0
    if supports_reasoning_effort(provider, model):
        body["reasoning_effort"] = reasoning_effort(provider, effort)
        headroom = _REASONING_HEADROOM[provider][body["reasoning_effort"]]
    body["max_completion_tokens" if provider == "groq" else "max_tokens"] = int(kw.get("max_tokens", 4096)) + headroom
    if tools:
        body["tools"] = to_openai_tools(tools, gemini=gemini)
    elif schema and (provider, model) not in _NO_JSON_SCHEMA:
        body["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": "answer", "schema": clean_schema(schema, gemini=gemini)},
        }
    elif schema:
        body["response_format"] = {"type": "json_object"}
    return body, schema


# --------------------------------------------------------------------------------------------- response translation
_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.S | re.I)


def extract_json(text: str) -> str:
    """Models sometimes wrap the object in fences or a sentence; return the bare object text when one is there."""
    t = text.strip()
    if m := _FENCE.match(t):
        t = m.group(1).strip()
    if not t.startswith("{"):
        i, j = t.find("{"), t.rfind("}")
        if 0 <= i < j:
            t = t[i : j + 1]
    return t


def _call_id() -> str:
    """Our own tool-call id. Providers issue long numeric ids (Gemini: `call_15110015416382250077`) that the PII guard
    rightly reads as account numbers; an id only has to be consistent inside one conversation, and letters-only cannot
    look like a number."""
    return "call_" + "".join(random.choices(string.ascii_lowercase, k=10))


def _loads_args(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    try:
        v = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    return v if isinstance(v, dict) else {}


def parse_response(data: dict[str, Any], *, wants_json: bool, request_id: str | None) -> Any:
    usage = data.get("usage") or {}
    u = NS(
        input_tokens=usage.get("prompt_tokens"), output_tokens=usage.get("completion_tokens"),
        cache_read_input_tokens=(usage.get("prompt_tokens_details") or {}).get("cached_tokens"),
    )  # fmt: skip
    rid = request_id or data.get("id")
    choices = data.get("choices") or []
    if not choices:  # Gemini returns no candidate when its safety filter blocks the prompt
        return NS(
            content=[], stop_reason="refusal", stop_details=NS(category="empty_response"), usage=u, _request_id=rid
        )
    choice = choices[0]
    msg = choice.get("message") or {}
    text = msg.get("content") or ""
    if isinstance(text, list):  # some gateways return parts
        text = "".join(p.get("text", "") for p in text if isinstance(p, dict))
    blocks: list[Any] = []
    calls = msg.get("tool_calls") or []
    if text.strip():
        blocks.append(TextBlock(extract_json(text) if wants_json and not calls else text))
    for tc in calls:
        fn = tc.get("function") or {}
        blocks.append(ToolUseBlock(
            id=_call_id(), name=fn.get("name", ""),
            input=_loads_args(fn.get("arguments")), extra_content=tc.get("extra_content"),
        ))  # fmt: skip
    finish = choice.get("finish_reason")
    if calls:
        stop = "tool_use"  # Gemini reports "stop" even when it called a tool
    elif finish == "length":
        stop = "max_tokens"
    elif finish == "content_filter":
        stop = "refusal"
    else:
        stop = "end_turn"
    details = NS(category=finish) if stop == "refusal" else None
    return NS(content=blocks, stop_reason=stop, stop_details=details, usage=u, _request_id=rid)


# ------------------------------------------------------------------------------------------------------ transport
_RETRY_IN = re.compile(r"try again in (?:(\d+)m)?\s*([\d.]+)(ms|s)", re.I)
_RETRY_DELAY = re.compile(r'"retryDelay"\s*:\s*"([\d.]+)s"')


def _retry_after(r: httpx.Response) -> float | None:
    h = r.headers.get("retry-after")
    if h:
        try:
            return float(h)
        except ValueError:
            pass
    body = r.text[:2000]
    if m := _RETRY_IN.search(body):
        secs = float(m.group(2)) / (1000 if m.group(3).lower() == "ms" else 1)
        return secs + 60 * int(m.group(1) or 0)
    if m := _RETRY_DELAY.search(body):
        return float(m.group(1))
    return None


def _error_info(r: httpx.Response) -> tuple[str, str | None, str | None]:
    try:
        err = r.json()
        err = err[0] if isinstance(err, list) and err else err
        err = (err or {}).get("error") or {}
        code = err.get("code")
        code = str(code) if code is not None else None
        # Groq's failed_generation errors quote the model's output: keep the code, drop the message
        message = "" if code == "tool_use_failed" else str(err.get("message", ""))[:300]
        gen = err.get("failed_generation") if code == "tool_use_failed" else None
        return message, code, (gen[:30000] if isinstance(gen, str) else None)
    except (ValueError, AttributeError):
        return "", None, None


def _post(provider: str, body: dict[str, Any]) -> httpx.Response:
    url = f"{BASE_URLS[provider]}/chat/completions"
    headers = {"Authorization": f"Bearer {_api_key(provider)}"}
    last = "unknown"
    for attempt in range(ATTEMPTS):
        try:
            r = _http().post(url, json=body, headers=headers)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last = type(exc).__name__
            _sleep(min(2.0**attempt, 8.0))
            continue
        status = r.status_code
        if status == 200:
            return r
        if status == 429:
            wait = _retry_after(r)
            if wait is not None and wait > MAX_RETRY_WAIT:
                _cooldown_until[provider] = _now() + wait
                raise ProviderUnavailable(f"{provider} rate limited, quota resets in {wait:.0f}s")
            last = "429"
            _sleep(min(wait if wait is not None else 2.0 ** (attempt + 1), MAX_RETRY_WAIT))
            continue
        if status >= 500:
            last = str(status)
            _sleep(min(2.0**attempt, 8.0))
            continue
        if status in (401, 403):
            log.error("llm_key_rejected provider=%s status=%s", provider, status)
            raise ProviderUnavailable(f"{provider} rejected the API key (HTTP {status})")
        if status == 413:
            raise ProviderUnavailable(f"{provider} request too large for the free-tier token limit")
        if status in (400, 404, 422):
            message, code, generation = _error_info(r)
            raise ProviderBadRequest(message or f"HTTP {status}", code, generation)
        raise ProviderUnavailable(f"{provider} HTTP {status}")
    raise ProviderUnavailable(f"{provider} failed after {ATTEMPTS} attempts (last: {last})")


def _recovered_answer(
    exc: ProviderBadRequest, schema: dict[str, Any] | None, tool_names: frozenset[str] = frozenset()
) -> Any | None:
    """Groq's gpt-oss models, asked for a final JSON answer while tools are declared, sometimes emit that JSON in a form
    Groq tries to parse as a tool call and rejects (`tool_use_failed`); the rejected text IS the finished answer. Use it as
    ordinary text when, and only when, it is a JSON object that has every field the answer schema requires. Two shapes
    occur: the bare answer object, and the answer wrapped as a call to a pseudo-tool, `{"name": "json", "arguments": {...}}`
    (unwrapped only when that name is not one of the tools actually declared). A genuinely malformed tool call
    (`<function=...>`) never starts with a brace and is not used. The text takes the same validation path as any model
    output (schema parse, PII scan, grounding checks); it is never logged."""
    gen = (exc.generation or "").strip()
    if exc.code != "tool_use_failed" or not gen or not schema:
        return None
    if m := _FENCE.match(gen):
        gen = m.group(1).strip()
    if not gen.startswith("{"):
        return None
    try:
        obj = json.loads(gen)
    except ValueError:
        return None
    if isinstance(obj, dict) and set(obj) == {"name", "arguments"} and obj["name"] not in tool_names:
        inner = obj["arguments"]
        if isinstance(inner, str):
            try:
                inner = json.loads(inner)
            except ValueError:
                return None
        obj, gen = inner, json.dumps(inner, ensure_ascii=False)
    required = set(schema.get("required") or [])
    if not isinstance(obj, dict) or not required or not required <= set(obj):
        return None
    data = {"choices": [{"message": {"content": gen}, "finish_reason": "stop"}]}
    return parse_response(data, wants_json=True, request_id=None)


_FORMAT_WORDS = ("response_format", "json_schema", "json schema", "structured", "json mode", "schema")


def complete(provider: str, model: str, kw: dict[str, Any]) -> Any:
    """One chat completion; returns an Anthropic-shaped response. Raises ProviderUnavailable / ProviderBadRequest."""
    if not _api_key(provider):
        raise ProviderUnavailable(f"no API key configured for {provider}")
    body, schema = build_body(provider, model, kw)
    _limiter(provider).acquire()
    while True:
        try:
            r = _post(provider, body)
            break
        except ProviderBadRequest as exc:
            fmt = (body.get("response_format") or {}).get("type")
            if fmt and any(w in str(exc).lower() for w in _FORMAT_WORDS):  # degrade the format and try again
                log.warning("llm_format_degraded provider=%s model=%s from=%s", provider, model, fmt)
                if fmt == "json_schema":
                    _NO_JSON_SCHEMA.add((provider, model))
                    body["response_format"] = {"type": "json_object"}
                else:
                    del body["response_format"]
                continue
            names = frozenset(str(t.get("name")) for t in (kw.get("tools") or []))
            if (recovered := _recovered_answer(exc, schema, names)) is not None:
                log.warning("llm_tool_use_failed_recovered provider=%s model=%s", provider, model)
                return recovered
            raise
    data = r.json()
    return parse_response(data, wants_json=schema is not None, request_id=r.headers.get("x-request-id"))
