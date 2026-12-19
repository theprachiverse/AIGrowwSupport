"""Loads config/policy.yaml once: compiled guard and banned-phrase regexes (versioned, never in code)."""

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

POLICY_PATH = Path(__file__).resolve().parents[2] / "config" / "policy.yaml"
GUARD_CATEGORIES = ("advice", "comparison", "returns", "account_specific")


@dataclass(frozen=True)
class Policy:
    version: int
    input_guards: dict[str, list[re.Pattern[str]]]
    output_banned: list[re.Pattern[str]]
    app_trouble: list[re.Pattern[str]]
    template_links: dict[str, str]


def load_policy(path: Path | str | None = None) -> Policy:
    raw = yaml.safe_load(Path(path or POLICY_PATH).read_text(encoding="utf-8"))
    guards = {c: [re.compile(p, re.I) for p in raw["input_guards"].get(c, [])] for c in GUARD_CATEGORIES}
    return Policy(
        version=int(raw["version"]),
        input_guards=guards,
        output_banned=[re.compile(p, re.I) for p in raw.get("output_banned", [])],
        app_trouble=[re.compile(p, re.I) for p in raw.get("app_trouble", [])],
        template_links=dict(raw.get("template_links", {})),
    )


@lru_cache(maxsize=1)
def get_policy() -> Policy:
    return load_policy()
