"""Gmail DRAFT creation (never send) via the M2 MCP server. Tool and argument names are UNVERIFIED until M2's schema is supplied."""

from sqlalchemy.orm import Session, sessionmaker

from app.mcp_clients.base import ServerCfg, call_tool
from app.settings import settings

TOOL = "create_draft"


def create_draft(
    to: list[str], subject: str, body: str, *, action_id: int, factory: sessionmaker[Session] | None = None
) -> str:
    server = ServerCfg("gmail", settings.mcp_gmail_command, settings.mcp_gmail_args)
    return call_tool(server, TOOL, {"to": to, "subject": subject, "body": body}, action_id=action_id, factory=factory)
