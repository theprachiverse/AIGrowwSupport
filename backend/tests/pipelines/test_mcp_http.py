"""The remote (Railway) MCP transport: a real Streamable HTTP round trip with a bearer token, no mocks of the SDK."""

import socket
import threading
import time
from typing import Any

import pytest
import uvicorn
from mcp.server.mcpserver import MCPServer
from mcp.types import CallToolResult, TextContent

from app.mcp_clients import base
from app.mcp_clients.base import MCPToolError, MCPUnknownOutcome, ServerCfg, call_tool_data

TOKEN = "t" * 40


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class _Bearer:
    """ASGI wrapper standing in for the real server's bearer middleware."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] == "http":
            auth = dict(scope["headers"]).get(b"authorization", b"").decode()
            if auth != f"Bearer {TOKEN}":
                await send({"type": "http.response.start", "status": 401, "headers": [(b"content-length", b"0")]})
                await send({"type": "http.response.body", "body": b""})
                return
        await self.app(scope, receive, send)


@pytest.fixture
def server_url() -> Any:
    mcp = MCPServer("fake-google")

    @mcp.tool()
    def google_docs_create(title: str) -> dict[str, str]:
        return {"document_id": "doc123", "document_url": "https://docs.google.com/document/d/doc123/edit"}

    @mcp.tool()
    def boom() -> CallToolResult:
        # what the real server does on a failure: isError true plus a structured error
        return CallToolResult(content=[TextContent(text="failed")], is_error=True)

    port = _free_port()
    app = _Bearer(mcp.streamable_http_app(stateless_http=True, json_response=True))
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}/mcp"
    server.should_exit = True
    thread.join(timeout=5)


def test_http_round_trip_returns_the_tools_data(monkeypatch: pytest.MonkeyPatch, server_url: str) -> None:
    monkeypatch.setattr(base.settings, "mcp_mode", "live")
    cfg = ServerCfg("google_docs", "node", [], server_url, TOKEN)
    ref, data = call_tool_data(cfg, "google_docs_create", {"title": "x"}, action_id=7)
    assert ref == "A-7"
    assert data["document_id"] == "doc123"


def test_wrong_token_is_an_unknown_outcome_not_a_success(monkeypatch: pytest.MonkeyPatch, server_url: str) -> None:
    monkeypatch.setattr(base.settings, "mcp_mode", "live")
    cfg = ServerCfg("google_docs", "node", [], server_url, "wrong-token-" + "x" * 30)
    with pytest.raises(MCPUnknownOutcome):
        call_tool_data(cfg, "google_docs_create", {"title": "x"}, action_id=1)


def test_tool_error_is_a_definite_failure(monkeypatch: pytest.MonkeyPatch, server_url: str) -> None:
    monkeypatch.setattr(base.settings, "mcp_mode", "live")
    cfg = ServerCfg("google_docs", "node", [], server_url, TOKEN)
    with pytest.raises(MCPToolError):
        call_tool_data(cfg, "boom", {}, action_id=1)


def test_clients_pass_the_remote_url_and_token(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.mcp_clients import gmail, google_docs

    monkeypatch.setattr(base.settings, "mcp_url", "https://mcp.example.up.railway.app/mcp")
    monkeypatch.setattr(base.settings, "mcp_auth_token", TOKEN)
    for cfg in (gmail._server(), google_docs._server()):
        assert cfg.url == "https://mcp.example.up.railway.app/mcp"
        assert cfg.token == TOKEN


def test_production_refuses_a_plain_http_or_tokenless_remote_mcp() -> None:
    from pydantic import ValidationError

    from app.settings import Settings

    base_kwargs: dict[str, Any] = {"app_env": "prod", "mcp_mode": "live", "_env_file": None}
    with pytest.raises(ValidationError):
        Settings(mcp_url="http://x/mcp", mcp_auth_token=TOKEN, **base_kwargs)
    with pytest.raises(ValidationError):
        Settings(mcp_url="https://x/mcp", mcp_auth_token="short", **base_kwargs)
    Settings(mcp_url="https://x/mcp", mcp_auth_token=TOKEN, **base_kwargs)
    Settings(mcp_url="http://localhost:3000/mcp", app_env="dev", mcp_mode="live", _env_file=None)  # type: ignore[call-arg]


def test_hosted_database_urls_get_the_psycopg_driver_and_origins_split() -> None:
    from app.settings import Settings

    for given in ("postgres://u:p@h:5432/db", "postgresql://u:p@h:5432/db", "postgresql+psycopg://u:p@h:5432/db"):
        assert Settings(database_url=given, _env_file=None).database_url == "postgresql+psycopg://u:p@h:5432/db"  # type: ignore[call-arg]
    assert Settings(database_url="sqlite:///x.db", _env_file=None).database_url == "sqlite:///x.db"  # type: ignore[call-arg]
    s = Settings(frontend_origin="https://a.vercel.app/, https://b.example.com", _env_file=None)  # type: ignore[call-arg]
    assert s.frontend_origins == ["https://a.vercel.app", "https://b.example.com"]
