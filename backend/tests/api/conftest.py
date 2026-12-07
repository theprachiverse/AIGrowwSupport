import pytest
from fastapi.testclient import TestClient

from app.api import deps
from app.auth import get_verifier
from app.main import create_app
from app.settings import settings
from tests.pipelines.conftest import allowlist, factory, script, store  # noqa: F401  (shared fakes)

TOKENS = {
    "sup": {"email": "support@example.com", "email_verified": True},
    "apr": {"email": "approver@example.com", "email_verified": True},
    "stranger": {"email": "stranger@example.com", "email_verified": True},
    "unverified": {"email": "support@example.com", "email_verified": False},
}


def _verify(token: str) -> dict:
    if token not in TOKENS:
        raise ValueError("bad token")
    return TOKENS[token]


@pytest.fixture
def client(factory, allowlist, monkeypatch):  # noqa: F811
    monkeypatch.setattr(
        settings, "allowed_users", {"support@example.com": "support", "approver@example.com": "approver"}
    )
    monkeypatch.setattr(settings, "mcp_mode", "mock")
    app = create_app()
    app.dependency_overrides[deps.get_factory] = lambda: factory
    app.dependency_overrides[deps.get_allowlist] = lambda: allowlist
    app.dependency_overrides[get_verifier] = lambda: _verify
    return TestClient(app)


def hdr(who: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {who}"}
