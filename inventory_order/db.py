"""Async SQLAlchemy engine and session factory."""

from __future__ import annotations

from typing import Any

import reflex as rx
from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


def create_engine(database_url: str | None = None) -> AsyncEngine:
    """Create an async engine and enable SQLite integrity/concurrency settings."""
    url = database_url or rx.config.get_config().async_db_url
    engine = create_async_engine(url, pool_pre_ping=True)

    if url.startswith("sqlite"):
        @event.listens_for(engine.sync_engine, "connect")
        def _set_sqlite_pragmas(
            dbapi_connection: Any,
            _connection_record: Any,
        ) -> None:
            cursor = dbapi_connection.cursor()
            try:
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.execute("PRAGMA busy_timeout=5000")
            finally:
                cursor.close()

    return engine


engine = create_engine()
SessionFactory: async_sessionmaker[AsyncSession] = async_sessionmaker(
    engine,
    expire_on_commit=False,
)
