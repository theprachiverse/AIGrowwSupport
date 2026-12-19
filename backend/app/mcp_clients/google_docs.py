"""Google Docs via the M2 MCP server (tool names verified against theprachiverse/mcp_server, 2026-12-18)."""

import re
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.mcp_clients.base import ServerCfg, call_tool, call_tool_data
from app.settings import settings

APPEND_TOOL = "google_docs_append_text"
CREATE_TOOL = "google_docs_create"


def _server() -> ServerCfg:
    return ServerCfg(
        "google_docs", settings.mcp_gdocs_command, settings.mcp_gdocs_args, settings.mcp_url, settings.mcp_auth_token
    )


def doc_url(doc_id: str) -> str:
    return f"https://docs.google.com/document/d/{doc_id}/edit"


def doc_id_from_url(url: str) -> str | None:
    m = re.search(r"/document/d/([^/?#]+)", url or "")
    return m.group(1) if m else None


def create_doc(title: str, *, action_id: int, factory: sessionmaker[Session] | None = None) -> str:
    """Creates an EMPTY document and returns its URL. The text goes in with a separate, approved append."""
    _, data = call_tool_data(_server(), CREATE_TOOL, {"title": title}, action_id=action_id, factory=factory)
    doc_id: Any = data.get("document_id")
    if not doc_id:
        doc_id = f"mock-doc-{action_id}" if settings.mcp_mode == "mock" else None
    if not doc_id:
        raise ValueError("the document server returned no document id")
    return str(data.get("document_url") or doc_url(str(doc_id)))


def append_text(
    doc_id: str, text: str, *, heading: str | None = None, action_id: int, factory: sessionmaker[Session] | None = None
) -> str:
    args: dict[str, Any] = {"document_id": doc_id, "text": text}
    if heading:
        args["heading"] = heading  # the server inserts it as a Heading 2 above the text
    return call_tool(_server(), APPEND_TOOL, args, action_id=action_id, factory=factory)
