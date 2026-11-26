"""Shared SQLAlchemy model base and timestamp helper."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.orm import DeclarativeBase, MappedAsDataclass


def utc_now_naive() -> datetime:
    """Return UTC as a naive value for consistent SQLite datetime round-trips."""
    return datetime.now(UTC).replace(tzinfo=None)


class Base(MappedAsDataclass, DeclarativeBase):
    """Dataclass-mapped SQLAlchemy base used by Reflex database migrations."""
