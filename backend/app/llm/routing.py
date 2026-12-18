"""Which provider and model serves which agent, in fallback order.

Default plan when both free-tier keys exist (each agent keeps its own request budget, and the reviewer is a different
model family from the answer writer, so their mistakes are less correlated):
  orchestrator, theme_labeler  -> Groq (fast model), then Gemini
  reviewer                     -> Groq (strong model), then Gemini
  everything else (rag, ...)   -> Gemini, then Groq
With one key every agent uses that provider. With none, the Anthropic SDK resolves its own credentials. Anthropic is
never added as a silent fallback next to the free providers.
"""

from dataclasses import dataclass

from app.settings import settings

ANTHROPIC, GEMINI, GROQ = "anthropic", "gemini", "groq"

_PREFER_GROQ_FAST = {"orchestrator", "theme_labeler"}
_PREFER_GROQ_STRONG = {"reviewer"}


@dataclass(frozen=True)
class Route:
    provider: str
    model: str

    @property
    def label(self) -> str:
        return f"{self.provider}:{self.model}"


def parse_route(spec: str) -> Route:
    provider, _, model = spec.partition(":")
    if provider not in (ANTHROPIC, GEMINI, GROQ) or not model:
        raise ValueError(f"bad LLM route {spec!r}; expected provider:model with provider anthropic|gemini|groq")
    return Route(provider, model)


def _default_model(provider: str, *, fast: bool = False) -> str:
    if provider == GROQ:
        return settings.groq_fast_model if fast else settings.groq_model
    return {GEMINI: settings.gemini_model, ANTHROPIC: settings.llm_model}[provider]


def configured_providers() -> list[str]:
    out = []
    if settings.groq_api_key:
        out.append(GROQ)
    if settings.gemini_api_key:
        out.append(GEMINI)
    return out


def routes_for(agent: str, *, injected_client: bool = False) -> list[Route]:
    """Ordered routes for `agent`. A client injected by tests/evals always means the Anthropic-shaped path."""
    if injected_client:
        return [Route(ANTHROPIC, settings.llm_model)]
    if settings.llm_routes.get(agent):
        return [parse_route(s) for s in settings.llm_routes[agent]]
    if settings.llm_provider != "auto":
        return [Route(settings.llm_provider, _default_model(settings.llm_provider, fast=agent in _PREFER_GROQ_FAST))]

    avail = configured_providers()
    if not avail:
        return [Route(ANTHROPIC, settings.llm_model)]
    if agent in _PREFER_GROQ_FAST | _PREFER_GROQ_STRONG:
        order = [GROQ, GEMINI]
    else:
        order = [GEMINI, GROQ]
    # Anthropic is never an automatic fallback: it is the most expensive provider, and a free-tier hiccup must not
    # silently start spending it. Opt in per agent with LLM_ROUTES, or pin everything with LLM_PROVIDER=anthropic.
    return [Route(p, _default_model(p, fast=agent in _PREFER_GROQ_FAST)) for p in order if p in avail]
