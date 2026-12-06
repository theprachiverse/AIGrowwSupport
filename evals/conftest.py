"""Shared fixtures for the evaluation suites (plan: Docs/eval.md).

Phase 0: marker registration only. Helpers (drain_queue, run_weekly, snapshot, diff) arrive
in Phase 11 (impl §15).
"""

import pytest


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "eval: runs over the assembled system (see Docs/eval.md)")
    config.addinivalue_line("markers", "live: calls the real Claude API (costs tokens)")
