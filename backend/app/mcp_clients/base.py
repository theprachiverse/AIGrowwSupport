"""MCP session helper with a mock mode (impl 11).

mock mode records the call in `mcp_mock_calls` and returns a fake reference, so the whole approve -> execute path is
testable without Google credentials. Live mode talks to the MCP server either over stdio (a child process, local use) or
over Streamable HTTP with a bearer token (MCP_URL + MCP_AUTH_TOKEN: the Railway deployment, where the MCP server is its
own service). Only the worker's environment carries the server credentials (the API process asserts they are absent,
see app/main.py).

Live tool names and arguments were verified against the MCP server's own source (theprachiverse/mcp_server).
"""

import asyncio
import json
import os
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.db.base import make_session_factory
from app.db.models import McpMockCall
from app.settings import settings

CALL_TIMEOUT_SECONDS = 60
PASSTHROUGH_ENV = (
    "GOOGLE_CLIENT_ID",
    "GOOGLE_CLIENT_SECRET",
    "GOOGLE_REFRESH_TOKEN",
    "PATH",
    "SYSTEMROOT",
    "HOME",
    "USERPROFILE",
)


class MCPToolError(Exception):
    """The server answered with a tool error: the write definitely did not happen."""


class MCPUnknownOutcome(Exception):
    """Timeout or transport failure: the write may or may not have happened. Never retried automatically (R11)."""


@dataclass
class ServerCfg:
    name: str
    command: str
    args: list[str] = field(default_factory=list)
    url: str = ""  # set: talk to a remote server over Streamable HTTP instead of spawning `command`
    token: str = ""  # bearer token for `url`

    def env(self) -> dict[str, str]:
        return {k: os.environ[k] for k in PASSTHROUGH_ENV if k in os.environ}


async def _call_http(server: ServerCfg, tool: str, args: dict[str, Any]) -> Any:
    from mcp import ClientSession
    from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

    headers = {"Authorization": f"Bearer {server.token}"} if server.token else None
    async with (
        create_mcp_http_client(headers=headers) as http,
        streamable_http_client(server.url, http_client=http) as (read, write),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        return await session.call_tool(tool, arguments=args)


async def _call(server: ServerCfg, tool: str, args: dict[str, Any]) -> Any:
    if server.url:
        return await _call_http(server, tool, args)
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(command=server.command, args=server.args, env=server.env())
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        return await session.call_tool(tool, arguments=args)


def _leaf_name(exc: BaseException) -> str:
    """The SDK wraps transport errors in nested ExceptionGroups: name the real error (e.g. MCPError for a rejected token)."""
    while isinstance(exc, BaseExceptionGroup) and exc.exceptions:
        exc = exc.exceptions[0]
    return type(exc).__name__


def record_mock_call(
    factory: sessionmaker[Session], action_id: int, server: str, tool: str, args: dict[str, Any]
) -> None:
    safe = {
        k: (f"<{len(v)} recipients>" if k == "to" and isinstance(v, list) else v) for k, v in args.items()
    }  # no addresses stored
    with factory() as s, s.begin():
        s.add(McpMockCall(action_id=action_id, server=server, tool=tool, args=safe))


def _data(result: Any) -> dict[str, Any]:
    """The tool's structured result (ids, urls). Empty if the server returned none: callers must tolerate that."""
    data = getattr(result, "structured_content", None) or getattr(result, "structuredContent", None)  # mcp 2.x / 1.x
    if isinstance(data, dict):
        return data
    for block in reversed(getattr(result, "content", None) or []):
        try:
            parsed = json.loads(str(getattr(block, "text", "")).splitlines()[-1])
        except (ValueError, IndexError):
            continue
        if isinstance(parsed, dict):
            return parsed
    return {}


def call_tool_data(
    server: ServerCfg, tool: str, args: dict[str, Any], *, action_id: int, factory: sessionmaker[Session] | None = None
) -> tuple[str, dict[str, Any]]:
    """Returns (external reference for the audit trail, the tool's result data). Mock mode returns no data."""
    if settings.mcp_mode == "mock":
        record_mock_call(factory or make_session_factory(), action_id, server.name, tool, args)
        return f"mock-{action_id}", {}
    try:
        result = asyncio.run(asyncio.wait_for(_call(server, tool, args), CALL_TIMEOUT_SECONDS))
    except Exception as exc:
        raise MCPUnknownOutcome(_leaf_name(exc)) from exc
    if getattr(result, "is_error", False) or getattr(result, "isError", False):
        # Checked here, not inside the transport: raised inside the SDK's task group it arrives wrapped in an
        # ExceptionGroup and would be mistaken for an unknown outcome.
        raise MCPToolError(tool)
    return f"A-{action_id}", _data(result)  # the visible marker in the document/draft is the durable reference


def call_tool(
    server: ServerCfg, tool: str, args: dict[str, Any], *, action_id: int, factory: sessionmaker[Session] | None = None
) -> str:
    """Returns an external reference for the audit trail."""
    return call_tool_data(server, tool, args, action_id=action_id, factory=factory)[0]
