"""agent_traces rows: IDs, tool names, token counts and request id. Never prompt text, output or thinking."""

import logging
import time
from typing import Any

from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from app.db.base import make_session_factory
from app.db.models import AgentTrace

log = logging.getLogger("llm.trace")

# A database that is down costs a full connect timeout per attempt, and every LLM call writes a trace. After a
# connection failure, skip standalone trace writes for a while instead of stalling each call.
_BREAKER_SECONDS = 60.0
_skip_until = 0.0


def usage_counts(resp: Any) -> dict[str, int | None]:
    u = getattr(resp, "usage", None)
    return {
        "tokens_in": getattr(u, "input_tokens", None),
        "tokens_out": getattr(u, "output_tokens", None),
        "cache_read_tokens": getattr(u, "cache_read_input_tokens", None),
    }


def write_trace(
    subject: tuple[str, int],
    *,
    agent: str,
    step: int,
    resp: Any,
    latency_ms: int,
    tool: str | None = None,
    tool_args: dict[str, Any] | None = None,
    result_summary: dict[str, Any] | None = None,
    session: Session | None = None,
    factory: sessionmaker[Session] | None = None,
) -> None:
    """Best effort: a tracing failure is logged (type only) and never breaks the request."""
    global _skip_until
    if session is None and time.monotonic() < _skip_until:
        return
    row = AgentTrace(
        subject_type=subject[0], subject_id=subject[1], agent=agent, step=step, tool=tool,
        tool_args=tool_args, result_summary=result_summary, latency_ms=latency_ms,
        request_id=getattr(resp, "_request_id", None), **usage_counts(resp),
    )  # fmt: skip
    try:
        if session is not None:
            session.add(row)
            session.flush()
        else:
            with (factory or make_session_factory())() as s, s.begin():
                s.add(row)
    except Exception as exc:  # noqa: BLE001
        if session is None and isinstance(exc, OperationalError):
            _skip_until = time.monotonic() + _BREAKER_SECONDS
        log.warning("trace_write_failed error_type=%s", type(exc).__name__)
