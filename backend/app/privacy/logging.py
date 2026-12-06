"""Last-resort PII scrubber for every log sink (arch §17, impl §5).

Logging rules this module backs up (the primary defence is never to log user text at all):
  * structlog events pass through `scrub_processor` as the last step before rendering
  * stdlib records (uvicorn, sqlalchemy, the anthropic SDK, our own `logging` calls) are scrubbed
    when the record is CREATED, by a log-record factory
  * tracebacks never include local variables (structlog's default does, which can hold raw text)

Why a record factory and not only a filter on the root logger: a filter on a logger is not
consulted for records from child loggers (`uvicorn.error`, `sqlalchemy.engine`, ...), and a
handler filter only covers handlers that exist when it is installed. The factory runs for every
record regardless of which logger created it or which handler later prints it.
"""

import logging
import traceback
from typing import Any

import structlog
from structlog.tracebacks import ExceptionDictTransformer
from structlog.typing import EventDict, WrappedLogger

from .types import redact


def _scrub(value: Any) -> Any:
    if isinstance(value, str):
        result = redact(value)
        return str(result.text) if result.had_pii else value
    if isinstance(value, dict):
        return {k: _scrub(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_scrub(v) for v in value]
    if isinstance(value, tuple):
        return tuple(_scrub(v) for v in value)
    return value


def scrub_processor(_logger: WrappedLogger, _method: str, event_dict: EventDict) -> EventDict:
    return {k: _scrub(v) for k, v in event_dict.items()}


def _scrub_record(record: logging.LogRecord) -> None:
    try:
        record.msg = _scrub(record.getMessage())
        record.args = ()
        if record.exc_info and record.exc_info[0] is not None:
            record.exc_text = _scrub("".join(traceback.format_exception(*record.exc_info)))
    except Exception:  # a broken log call must never leak or crash; withhold the message
        record.msg = "[log message withheld: scrubber error]"
        record.args = ()
        record.exc_info = None
        record.exc_text = None


class ScrubFilter(logging.Filter):
    """Handler- or logger-level equivalent of the record factory (kept for explicit attachment)."""

    def filter(self, record: logging.LogRecord) -> bool:
        _scrub_record(record)
        return True


def _install_record_factory() -> None:
    previous = logging.getLogRecordFactory()
    if getattr(previous, "pii_scrubbing", False):
        return

    def factory(*args: Any, **kwargs: Any) -> logging.LogRecord:
        record = previous(*args, **kwargs)
        _scrub_record(record)
        return record

    factory.pii_scrubbing = True  # type: ignore[attr-defined]
    logging.setLogRecordFactory(factory)


def configure_logging() -> None:
    """Idempotent. Call once at process start (API and worker)."""
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            # show_locals=False: local variables can hold raw request text
            structlog.processors.ExceptionRenderer(ExceptionDictTransformer(show_locals=False)),
            scrub_processor,  # must stay last before rendering
            structlog.processors.JSONRenderer(),
        ],
    )
    _install_record_factory()
