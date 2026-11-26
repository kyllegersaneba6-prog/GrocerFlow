"""Test database fixtures."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from inventory_order.db import create_engine
from inventory_order.models import Base


@pytest.fixture
def session_factory(
    tmp_path: Path,
) -> Iterator[async_sessionmaker[AsyncSession]]:
    """Create an isolated SQLite database for each test."""
    database_path = tmp_path / "inventory-test.db"
    test_engine = create_engine(f"sqlite+aiosqlite:///{database_path.as_posix()}")

    async def create_tables() -> None:
        async with test_engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

    asyncio.run(create_tables())
    factory = async_sessionmaker(test_engine, expire_on_commit=False)
    try:
        yield factory
    finally:
        asyncio.run(test_engine.dispose())
