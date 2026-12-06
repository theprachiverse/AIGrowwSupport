import json
import logging

import pytest
import structlog

from app.privacy.logging import ScrubFilter, configure_logging

from .util import FAKE_PAN


@pytest.fixture(autouse=True)
def _configured():
    configure_logging()
    yield
    structlog.reset_defaults()


def test_structlog_event_with_pan_is_scrubbed(capsys):
    structlog.get_logger().info("question_received", detail={"text": f"my pan is {FAKE_PAN}"},
                                items=[f"x {FAKE_PAN}"])
    captured = capsys.readouterr().out
    assert FAKE_PAN not in captured
    assert "[REDACTED_PAN]" in captured
    assert json.loads(captured.strip().splitlines()[-1])["event"] == "question_received"


def test_stdlib_child_logger_with_its_own_handler_is_scrubbed(capsys):
    """A filter on the ROOT logger would miss this. The record factory covers it."""
    import io

    stream = io.StringIO()
    child = logging.getLogger("uvicorn.error.test_child")
    child.propagate = False
    child.setLevel(logging.INFO)
    handler = logging.StreamHandler(stream)
    child.addHandler(handler)
    try:
        child.info("user said %s", f"PAN {FAKE_PAN}")
    finally:
        child.removeHandler(handler)
    assert FAKE_PAN not in stream.getvalue()
    assert "[REDACTED_PAN]" in stream.getvalue()


def test_exception_text_in_stdlib_log_is_scrubbed():
    import io

    stream = io.StringIO()
    logger = logging.getLogger("test.exc")
    logger.propagate = False
    logger.setLevel(logging.INFO)
    handler = logging.StreamHandler(stream)
    logger.addHandler(handler)
    try:
        try:
            raise ValueError(f"bad value {FAKE_PAN}")
        except ValueError:
            logger.exception("job failed")
    finally:
        logger.removeHandler(handler)
    assert FAKE_PAN not in stream.getvalue()
    assert "ValueError" in stream.getvalue()


def test_structlog_tracebacks_never_include_local_variables(capsys):
    def work() -> None:
        secret_local = "TOPSECRET-LOCAL-VALUE-12345"  # noqa: F841 - would show with show_locals=True
        raise RuntimeError("boom")

    try:
        work()
    except RuntimeError:
        structlog.get_logger().exception("job_failed")
    captured = capsys.readouterr().out
    assert "RuntimeError" in captured
    assert "TOPSECRET-LOCAL-VALUE-12345" not in captured
    assert "secret_local" not in captured


def test_exception_message_in_structlog_is_scrubbed(capsys):
    try:
        raise ValueError(f"bad value {FAKE_PAN}")
    except ValueError:
        structlog.get_logger().exception("job_failed")
    assert FAKE_PAN not in capsys.readouterr().out


def test_a_broken_log_call_is_withheld_not_leaked():
    import io

    stream = io.StringIO()
    logger = logging.getLogger("test.broken")
    logger.propagate = False
    logger.setLevel(logging.INFO)
    handler = logging.StreamHandler(stream)
    logger.addHandler(handler)
    try:
        logger.info("needs two args %s %s", f"pan {FAKE_PAN}")  # arg mismatch
    finally:
        logger.removeHandler(handler)
    assert FAKE_PAN not in stream.getvalue()


def test_configure_logging_is_idempotent():
    configure_logging()
    first = logging.getLogRecordFactory()
    configure_logging()
    assert logging.getLogRecordFactory() is first  # not wrapped a second time
    assert getattr(first, "pii_scrubbing", False)


def test_scrub_filter_works_when_attached_explicitly():
    record = logging.LogRecord("x", logging.INFO, "f", 1, "pan %s", (FAKE_PAN,), None)
    ScrubFilter().filter(record)
    assert FAKE_PAN not in record.getMessage()
