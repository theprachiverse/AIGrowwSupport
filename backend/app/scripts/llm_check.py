"""Live check of the LLM providers. Run once after putting GEMINI_API_KEY / GROQ_API_KEY in `.env`:

    cd backend && uv run python -m app.scripts.llm_check

1. lists each provider's models and says whether the configured model names exist,
2. sends one tiny structured request and one tool-calling request through every agent route.
It prints provider, model, latency and pass/fail only. Keys and response bodies are never printed.
"""

import time
from typing import Any

import httpx

from app.llm import client as llm
from app.llm import providers, routing
from app.llm.client import StrictModel
from app.settings import settings

AGENTS = ("orchestrator", "reviewer", "rag", "theme_labeler", "confusion", "pulse_writer", "explainer")


class Ping(StrictModel):
    intent: str  # "factual" or "advice"
    topic: str


def list_models(provider: str) -> set[str]:
    key = providers._api_key(provider)
    r = httpx.get(f"{providers.BASE_URLS[provider]}/models", headers={"Authorization": f"Bearer {key}"}, timeout=30)
    r.raise_for_status()
    ids = {str(m.get("id", "")).removeprefix("models/") for m in r.json().get("data", [])}
    return ids


def check_models() -> None:
    wanted = {
        "gemini": [settings.gemini_model],
        "groq": [settings.groq_model, settings.groq_fast_model],
    }
    for provider in routing.configured_providers():
        try:
            have = list_models(provider)
        except Exception as exc:  # noqa: BLE001
            print(f"[{provider}] cannot list models: {type(exc).__name__} (is the key valid?)")
            continue
        print(f"[{provider}] key ok, {len(have)} models visible")
        for m in wanted[provider]:
            print(f"    {'OK     ' if m in have else 'MISSING'} {m}")
            if m not in have:
                near = sorted(x for x in have if x.split("/")[-1].split("-")[0] == m.split("/")[-1].split("-")[0])[:6]
                print(f"            similar: {', '.join(near) or 'none'}")


def ping(agent: str) -> None:
    for route in routing.routes_for(agent):
        t0 = time.monotonic()
        try:
            out: Any = llm.structured(
                agent=agent, subject=("check", 0), system="Classify the investor question. intent is factual or advice. topic is a short slug.",
                user="What is the exit load of a mutual fund?", schema=Ping, effort="low", max_tokens=400,
            )  # fmt: skip
            status = f"ok  intent={out.intent}"
        except Exception as exc:  # noqa: BLE001
            status = f"FAIL {type(exc).__name__}: {str(exc)[:160]}"
        print(f"  {agent:14s} first route {route.label:45s} {time.monotonic() - t0:5.1f}s  {status}")
        break  # structured() walks the whole fallback chain itself; the first route is what we report


def ping_tools(agent: str = "rag") -> None:
    t0 = time.monotonic()
    tools = [{"name": "lookup", "description": "Look up a term.", "input_schema": {
        "type": "object", "additionalProperties": False, "required": ["term"], "properties": {"term": {"type": "string"}}}}]  # fmt: skip
    try:
        res = llm.agent_turn(
            agent=agent, subject=("check", 0), system="Use the lookup tool once for the term in the question, then answer in one sentence.",
            user="What is NAV?", tools=tools, handlers={"lookup": lambda a: "NAV is the per-unit value of a fund."}, effort="low",
        )  # fmt: skip
        ok = [c[0] for c in res.tool_calls] == ["lookup"] and bool(res.text)
        status = "ok  tool call + final answer" if ok else f"WARN tool_calls={res.tool_calls}"
    except Exception as exc:  # noqa: BLE001
        status = f"FAIL {type(exc).__name__}: {str(exc)[:160]}"
    print(f"  {agent:14s} tool loop                                           {time.monotonic() - t0:5.1f}s  {status}")


def main() -> None:
    if not routing.configured_providers() and not settings.anthropic_api_key:
        print("No GEMINI_API_KEY / GROQ_API_KEY / ANTHROPIC_API_KEY found (checked .env and the environment).")
        return
    check_models()
    print("\nStructured output, per agent:")
    for a in AGENTS:
        ping(a)
    print("\nTool calling:")
    ping_tools("rag")
    print("\nCooldowns:", {p: round(providers.cooldown_remaining(p)) for p in ("gemini", "groq")})


if __name__ == "__main__":
    main()
