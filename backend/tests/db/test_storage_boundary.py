"""Phase 2: the storage boundary refuses un-redacted text and PII (impl 6 tests)."""

from datetime import date

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.exc import StatementError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.base import EMBEDDING_DIM, Base
from app.db.models import Chunk, Job, Question, Review, Source
from app.privacy import redact
from app.privacy.types import PIILeakError, RedactedText, _trust


@pytest.fixture
def session():
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


def _question(text):
    return Question(text=text, iso_year=2026, iso_week=49)


def _flush_error(session, obj):
    session.add(obj)
    with pytest.raises(StatementError) as ei:
        session.flush()
    session.rollback()
    return ei.value.orig


def test_plain_str_is_rejected(session):
    assert isinstance(_flush_error(session, _question("What is NAV?")), TypeError)


def test_pii_that_bypasses_the_firewall_is_caught(session):
    sneaky = _trust("my PAN is ABCDE1234F")  # bypasses redact() on purpose
    assert isinstance(_flush_error(session, _question(sneaky)), PIILeakError)


def test_redacted_text_round_trips_and_comes_back_trusted(session):
    r = redact("My PAN is ABCDE1234F, what is exit load?")
    assert r.had_pii
    session.add(_question(r.text))
    session.commit()
    got = session.scalars(select(Question)).one()
    assert isinstance(got.text, RedactedText)
    assert "ABCDE1234F" not in got.text and "[REDACTED_PAN]" in got.text


def test_review_text_is_guarded_too(session):
    ok = redact("app crashes on login")
    session.add(Review(external_review_id="r1", review_date=date(2026, 12, 1), text=ok.text))
    session.commit()
    assert isinstance(
        _flush_error(
            session, Review(external_review_id="r2", review_date=date(2026, 12, 1), text="raw")
        ),
        TypeError,
    )


def test_json_columns_are_scanned(session):
    session.add(Job(kind="x", payload={"note": "card ABCDE1234F"}))
    with pytest.raises(StatementError) as ei:
        session.flush()
    assert isinstance(ei.value.orig, PIILeakError)


def test_corpus_text_is_plain_and_embedding_dimension_is_checked(session):
    session.add(
        Source(
            id="s",
            url="https://groww.in/x",
            title="t",
            publisher="GROWW",
            kind="corpus",
            format="html",
            refresh_mode="auto",
            volatility="stable",
            m1_status="confirmed",
        )
    )
    session.commit()
    session.add(
        Chunk(
            id="s:a:0:abcd1234",
            source_id="s",
            text="plain official text",
            content_hash="h",
            embedding=[0.0] * EMBEDDING_DIM,
        )
    )
    session.commit()
    assert session.scalars(select(Chunk)).one().active is True
    assert isinstance(
        _flush_error(
            session,
            Chunk(id="bad", source_id="s", text="t", content_hash="h", embedding=[0.1, 0.2]),
        ),
        ValueError,
    )


def test_error_message_never_contains_the_value(session):
    err = _flush_error(session, _question(_trust("PAN ABCDE1234F")))
    assert "ABCDE1234F" not in str(err)
