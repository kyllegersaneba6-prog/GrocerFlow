"""Async SQLAlchemy engine and session factory."""

from __future__ import annotations

import logging
from typing import Any

import reflex as rx
from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


logger = logging.getLogger(__name__)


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
                # Concurrent Reflex sessions can hold read transactions while
                # account creation commits. WAL allows readers and a writer to
                # proceed together; the timeout still serializes competing writers.
                cursor.execute("PRAGMA busy_timeout=30000")
                try:
                    cursor.execute("PRAGMA journal_mode=WAL")
                    journal_mode = cursor.fetchone()
                    if not journal_mode or journal_mode[0].lower() != "wal":
                        logger.warning(
                            "SQLite WAL mode was not enabled (reported mode: %s)",
                            journal_mode[0] if journal_mode else "unknown",
                        )
                except Exception as exc:
                    # Keep reads available when an external SQLite viewer still
                    # holds the file; retry WAL setup on the next connection.
                    logger.warning("Could not enable SQLite WAL mode: %s", exc)
            finally:
                cursor.close()

    return engine


engine = create_engine()
SessionFactory: async_sessionmaker[AsyncSession] = async_sessionmaker(
    engine,
    expire_on_commit=False,
)
