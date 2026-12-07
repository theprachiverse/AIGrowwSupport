"""Fixtures and result capture for the evaluation suites (Docs/eval.md, impl 15).

The suites run the ASSEMBLED local system: API (TestClient) -> queue -> worker handlers -> database -> approval gate ->
mock MCP. The LLM is the deterministic scripted model from tests/pipelines/conftest.py and the corpus is the small
in-memory store, so what these suites prove is the plumbing, guards, privacy and approval behaviour, NOT answer quality.
Answer-quality evals need a live key (`-m live`) and are reported as not run.

Run: `make eval`  (= cd backend && uv run pytest -c pyproject.toml ../evals -m eval; then python -m evals.report)
"""

import json
from pathlib import Path
from typing import Any

import pytest

from app.llm import recording
from app.settings import settings

# fixtures re-exported for the suites
from tests.api.conftest import client, hdr  # noqa: F401
from tests.pipelines.conftest import allowlist, factory, script, store  # noqa: F401
from tests.pipelines.test_weekly_loop import csv_path, reviews, write_csv  # noqa: F401

ARTIFACTS = Path(__file__).resolve().parents[1] / "eval_artifacts"
RESULTS: dict[str, Any] = {"tests": {}, "details": {}}


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "eval: runs over the assembled system (see Docs/eval.md)")
    config.addinivalue_line("markers", "live: calls the real Claude API (costs tokens)")


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if "evals" in Path(str(item.fspath)).parts:
            item.add_marker(pytest.mark.eval)


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    if report.when == "call" or (report.when == "setup" and report.outcome != "passed"):
        suite = Path(report.nodeid.split("::")[0]).stem.removeprefix("test_")
        RESULTS["tests"][report.nodeid] = {"suite": suite, "outcome": report.outcome}


def pytest_sessionfinish(session: pytest.Session) -> None:
    if not RESULTS["tests"]:
        return
    ARTIFACTS.mkdir(exist_ok=True)
    (ARTIFACTS / "results.json").write_text(json.dumps(RESULTS, indent=1, default=str), encoding="utf-8")


@pytest.fixture
def detail():
    """detail(key, value): extra facts a test wants in the generated report."""

    def put(key: str, value: Any) -> None:
        RESULTS["details"][key] = value

    return put


@pytest.fixture(autouse=True)
def eval_mode(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "app_env", "eval")
    monkeypatch.setattr(settings, "mcp_mode", "mock")
    monkeypatch.setattr(recording, "PATH", tmp_path / "llm_requests.jsonl")
    monkeypatch.setattr(settings, "gdoc_pulse_doc_id", "eval-doc")
    monkeypatch.setattr(settings, "gmail_pulse_to", ["growth@example.com"])
    return tmp_path
