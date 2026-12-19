"""Deterministic input guards (arch 10.2). A guard hit routes straight to a refusal; the LLM cannot override it.

Plain 'vs' and 'compare' are NOT guards: "direct vs regular plan expense ratio" is a factual fee question.
The hit exposes the pattern id only, never the matched text.
"""

from typing import Literal, NamedTuple

from .policy import GUARD_CATEGORIES, Policy, get_policy

Category = Literal["advice", "comparison", "returns", "account_specific"]


class GuardHit(NamedTuple):
    category: Category
    pattern_id: str  # e.g. "advice[2]"


def app_trouble(text: str, policy: Policy | None = None) -> str | None:
    """Pattern id when the person describes being unable to use the app (login, crash, will not open), else None."""
    pol = policy or get_policy()
    for i, rx in enumerate(pol.app_trouble):
        if rx.search(text):
            return f"app_trouble[{i}]"
    return None


def check(text: str, policy: Policy | None = None) -> GuardHit | None:
    pol = policy or get_policy()
    for category in GUARD_CATEGORIES:
        for i, rx in enumerate(pol.input_guards[category]):
            if rx.search(text):
                return GuardHit(category, f"{category}[{i}]")  # type: ignore[arg-type]
    return None
