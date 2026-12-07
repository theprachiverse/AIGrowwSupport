"""Database foundation: lazy engine, session factory and the storage-boundary column types.

Column types enforce the Privacy Firewall at the last line of defence (arch 5.4, impl 6):
 - `RedactedTextType` accepts only `RedactedText` and re-scans it,
 - `CleanJSONType` re-scans the serialised JSON,
 - `EmbeddingType` is pgvector `vector(384)` on PostgreSQL and a JSON list elsewhere (SQLite in tests).
The engine is created on first use, so importing models never needs a running database.
"""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from typing import Any

from sqlalchemy import BigInteger, Engine, Integer, Text, create_engine
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.types import JSON, TypeDecorator

from app.privacy.detectors import find_pii
from app.privacy.normalize import normalize
from app.privacy.types import PIILeakError, RedactedText, _trust
from app.settings import settings

EMBEDDING_DIM = 384

# BIGSERIAL on PostgreSQL; plain INTEGER PRIMARY KEY on SQLite so it auto-increments there.
BigIntPK = BigInteger().with_variant(Integer, "sqlite")


class Base(DeclarativeBase):
    pass


class RedactedTextType(TypeDecorator[str]):
    """Text column that only accepts text that passed the firewall."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Any) -> str | None:
        if value is None:
            return None
        if not isinstance(value, RedactedText):
            raise TypeError(
                "column requires RedactedText; pass text through privacy.redact/assert_clean"
            )
        if find_pii(normalize(value)):
            raise PIILeakError("PII detected at storage boundary")
        return str(value)

    def process_result_value(self, value: Any, dialect: Any) -> Any:
        return None if value is None else _trust(value)


class CleanJSONType(TypeDecorator[Any]):
    """JSON(B) column whose serialised content is re-scanned for PII on every write."""

    impl = JSON
    cache_ok = True

    def load_dialect_impl(self, dialect: Any) -> Any:
        return dialect.type_descriptor(JSONB() if dialect.name == "postgresql" else JSON())

    def process_bind_param(self, value: Any, dialect: Any) -> Any:
        if value is not None and find_pii(normalize(json.dumps(value, ensure_ascii=False))):
            raise PIILeakError("PII detected in JSON at storage boundary")
        return value


class EmbeddingType(TypeDecorator[list[float]]):
    impl = JSON
    cache_ok = True

    def load_dialect_impl(self, dialect: Any) -> Any:
        if dialect.name == "postgresql":
            from pgvector.sqlalchemy import Vector

            return dialect.type_descriptor(Vector(EMBEDDING_DIM))
        return dialect.type_descriptor(JSON())

    def process_bind_param(self, value: Any, dialect: Any) -> Any:
        if value is None:
            return None
        vec = [float(x) for x in value]
        if len(vec) != EMBEDDING_DIM:
            raise ValueError(f"embedding must have {EMBEDDING_DIM} dimensions, got {len(vec)}")
        return vec


def text_array() -> Any:
    """TEXT[] on PostgreSQL, a JSON list elsewhere."""
    return JSON().with_variant(ARRAY(Text), "postgresql")


def bigint_array() -> Any:
    return JSON().with_variant(ARRAY(BigInteger), "postgresql")


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    return create_engine(
        settings.database_url, echo=False, hide_parameters=True, pool_pre_ping=True
    )


def make_session_factory(engine: Engine | None = None) -> sessionmaker[Session]:
    return sessionmaker(engine or get_engine(), expire_on_commit=False)


@contextmanager
def session_scope(factory: sessionmaker[Session] | None = None) -> Iterator[Session]:
    """One transaction: commit on success, roll back on error."""
    s = (factory or make_session_factory())()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()
