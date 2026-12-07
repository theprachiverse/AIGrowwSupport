from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session, sessionmaker

from app.db.base import make_session_factory
from app.retrieval.sources import Allowlist


def get_factory() -> sessionmaker[Session]:
    return make_session_factory()


def get_session(factory: Annotated[sessionmaker[Session], Depends(get_factory)]) -> Iterator[Session]:
    """One session per request. Mutating endpoints call `s.commit()` explicitly; anything else rolls back on close."""
    with factory() as s:
        yield s


def get_allowlist() -> Allowlist:
    from app.retrieval.runtime import get_allowlist as _get

    return _get()


DB = Annotated[Session, Depends(get_session)]
