"""Alembic environment. The URL comes from app.settings (DATABASE_URL); nothing is hard-coded."""

from alembic import context
from sqlalchemy import create_engine

from app.settings import settings

config = context.config


def run_migrations_offline() -> None:
    context.configure(
        url=settings.database_url, literal_binds=True, dialect_opts={"paramstyle": "named"}
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_engine(settings.database_url, hide_parameters=True)
    with engine.connect() as connection:
        context.configure(connection=connection)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
