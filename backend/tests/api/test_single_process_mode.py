"""RUN_WORKER_IN_API: one process for small hosts. The default keeps the API free of worker credentials."""

import pytest
from fastapi.testclient import TestClient

from app import main as app_main
from app import worker
from app.settings import settings


def test_default_still_refuses_worker_credentials(monkeypatch):
    monkeypatch.setattr(settings, "run_worker_in_api", False)
    monkeypatch.setenv("GROQ_API_KEY", "x")
    with pytest.raises(RuntimeError, match="worker-only credentials"):
        app_main.create_app()


def test_single_process_mode_allows_credentials_and_runs_the_worker_thread(monkeypatch):
    monkeypatch.setattr(settings, "run_worker_in_api", True)
    monkeypatch.setenv("GROQ_API_KEY", "x")
    started: list[bool] = []
    monkeypatch.setattr(worker, "main", lambda **kw: started.append(kw["standalone"]) or worker._stop.wait(5))
    app = app_main.create_app()
    with TestClient(app) as c:
        assert c.get("/health").status_code == 200
    assert started == [False]  # ran as a thread, not as the standalone entrypoint
    assert worker._stop.is_set()  # and was told to stop at shutdown
