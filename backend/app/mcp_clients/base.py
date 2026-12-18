"""MCP session helper with a mock mode (impl 11).

mock mode records the call in `mcp_mock_calls` and returns a fake reference, so the whole approve -> execute path is
testable without Google credentials. Live mode talks to a stdio MCP server; only the worker's environment carries the
server credentials (the API process asserts they are absent, see app/main.py).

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

    def env(self) -> dict[str, str]:
        return {k: os.environ[k] for k in PASSTHROUGH_ENV if k in os.environ}


async def _call(server: ServerCfg, tool: str, args: dict[str, Any]) -> Any:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(command=server.command, args=server.args, env=server.env())
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        result = await session.call_tool(tool, arguments=args)
        if result.is_error:
            raise MCPToolError(tool)
        return result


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
    data = getattr(result, "structuredContent", None)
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
    except MCPToolError:
        raise
    except Exception as exc:
        raise MCPUnknownOutcome(type(exc).__name__) from exc
    return f"A-{action_id}", _data(result)  # the visible marker in the document/draft is the durable reference


def call_tool(
    server: ServerCfg, tool: str, args: dict[str, Any], *, action_id: int, factory: sessionmaker[Session] | None = None
) -> str:
    """Returns an external reference for the audit trail."""
    return call_tool_data(server, tool, args, action_id=action_id, factory=factory)[0]
