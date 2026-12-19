"""Gmail via the M2 MCP server (tool names verified against theprachiverse/mcp_server, 2026-12-18).

create_draft only saves a draft. send_email is reached only through the approver's explicit "Send" click on a reviewed
draft (see approvals.actions.send_reviewed_draft) and only when GMAIL_SEND_ENABLED is on.
"""

from sqlalchemy.orm import Session, sessionmaker

from app.mcp_clients.base import ServerCfg, call_tool_data
from app.settings import settings

DRAFT_TOOL = "gmail_create_draft"
SEND_TOOL = "gmail_send_email"
DRAFTS_URL = "https://mail.google.com/mail/u/0/#drafts"
SENT_URL = "https://mail.google.com/mail/u/0/#sent"


def _server() -> ServerCfg:
    return ServerCfg(
        "gmail", settings.mcp_gmail_command, settings.mcp_gmail_args, settings.mcp_url, settings.mcp_auth_token
    )


def _message(to: list[str], subject: str, body: str, html: str | None) -> dict[str, object]:
    """HTML mail: the approved HTML is the body (the server has no multipart option); plain text otherwise."""
    if html:
        return {"to": to, "subject": subject, "body": html, "body_type": "html"}
    return {"to": to, "subject": subject, "body": body}


def create_draft(
    to: list[str],
    subject: str,
    body: str,
    *,
    html: str | None = None,
    action_id: int,
    factory: sessionmaker[Session] | None = None,
) -> tuple[str, str]:
    """Returns (reference, URL where the draft can be reviewed)."""
    ref, data = call_tool_data(
        _server(), DRAFT_TOOL, _message(to, subject, body, html), action_id=action_id, factory=factory
    )
    msg = data.get("message_id")
    return ref, f"{DRAFTS_URL}?compose={msg}" if msg else DRAFTS_URL


def send_email(
    to: list[str],
    subject: str,
    body: str,
    *,
    html: str | None = None,
    action_id: int,
    factory: sessionmaker[Session] | None = None,
) -> tuple[str, str]:
    """Sends for real. Returns (reference, URL of the sent folder)."""
    ref, _ = call_tool_data(
        _server(), SEND_TOOL, _message(to, subject, body, html), action_id=action_id, factory=factory
    )
    return ref, SENT_URL
