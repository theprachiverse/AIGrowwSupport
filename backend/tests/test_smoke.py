"""Phase 0 smoke tests: the app boots, settings load, the worker starts and stops.

They also keep `pytest` from exiting with code 5 ("no tests collected"), which would fail CI.
"""

import logging

import pytest
from fastapi.testclient import TestClient

from app import worker
from app.main import app
from app.settings import Settings


def test_health_returns_ok() -> None:
    res = TestClient(app).get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_settings_defaults() -> None:
    s = Settings(_env_file=None)
    assert s.app_env == "dev"
    assert s.tz_name == "Asia/Kolkata"
    assert s.llm_model == "claude-opus-5-5"
    assert s.allowed_users == {}


def test_settings_parse_json_values(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALLOWED_USERS", '{"a@example.com":"approver","b@example.com":"support"}')
    monkeypatch.setenv("GMAIL_PULSE_TO", '["growth@example.com"]')
    monkeypatch.setenv("APP_ENV", "eval")
    s = Settings(_env_file=None)
    assert s.allowed_users == {"a@example.com": "approver", "b@example.com": "support"}
    assert s.gmail_pulse_to == ["growth@example.com"]
    assert s.app_env == "eval"


def test_settings_reject_unknown_role(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALLOWED_USERS", '{"a@example.com":"admin"}')
    with pytest.raises(ValueError):
        Settings(_env_file=None)


def test_worker_logs_start_and_stops(caplog: pytest.LogCaptureFixture) -> None:
    worker._stop.set()  # make the idle loop return immediately
    try:
        with caplog.at_level(logging.INFO, logger="worker"):
            worker.main()
    finally:
        worker._stop.clear()
    assert any("worker started" in r.getMessage() for r in caplog.records)
