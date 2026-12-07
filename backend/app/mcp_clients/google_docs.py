"""Google Docs append via the M2 MCP server. Tool and argument names are UNVERIFIED until the owner supplies M2's schema."""

from sqlalchemy.orm import Session, sessionmaker

from app.mcp_clients.base import ServerCfg, call_tool
from app.settings import settings

TOOL = "append_text"


def append_text(doc_id: str, text: str, *, action_id: int, factory: sessionmaker[Session] | None = None) -> str:
    server = ServerCfg("google_docs", settings.mcp_gdocs_command, settings.mcp_gdocs_args)
    return call_tool(server, TOOL, {"document_id": doc_id, "text": text}, action_id=action_id, factory=factory)
