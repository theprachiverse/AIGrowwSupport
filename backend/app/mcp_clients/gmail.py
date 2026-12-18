"""Gmail DRAFT creation (never send) via the M2 MCP server. Tool name verified against theprachiverse/mcp_server (list_tools, 2026-12-18)."""

from sqlalchemy.orm import Session, sessionmaker

from app.mcp_clients.base import ServerCfg, call_tool
from app.settings import settings

TOOL = "gmail_create_draft"  # theprachiverse/mcp_server; its separate gmail_send_email tool is never called here


def create_draft(
    to: list[str], subject: str, body: str, *, action_id: int, factory: sessionmaker[Session] | None = None
) -> str:
    server = ServerCfg("gmail", settings.mcp_gmail_command, settings.mcp_gmail_args)
    return call_tool(server, TOOL, {"to": to, "subject": subject, "body": body}, action_id=action_id, factory=factory)
