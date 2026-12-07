"""Eval mode only: append each serialised LLM request to eval_artifacts/llm_requests.jsonl (PII eval greps it)."""

import json
from pathlib import Path
from typing import Any

from app.settings import settings

PATH = Path(__file__).resolve().parents[3] / "eval_artifacts" / "llm_requests.jsonl"


def record_request(kwargs: dict[str, Any], path: Path | None = None) -> None:
    if settings.app_env != "eval" and path is None:
        return
    target = path or PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as f:
        f.write(json.dumps(kwargs, default=str, ensure_ascii=False) + "\n")
