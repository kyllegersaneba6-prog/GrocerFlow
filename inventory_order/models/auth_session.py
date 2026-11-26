"""Revocable server-side login sessions keyed by a hash of Reflex's token."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from inventory_order.models.base import Base, utc_now_naive


class AuthSession(Base):
    """An expiring login session; the raw Reflex client token is never stored."""

    __tablename__ = "auth_sessions"
    __table_args__ = (
        Index("ix_auth_sessions_user_id", "user_id"),
        Index("ix_auth_sessions_expires_at", "expires_at"),
    )

    session_token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=False))
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False),
        default_factory=utc_now_naive,
        init=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False),
        default_factory=utc_now_naive,
        init=False,
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=False),
        default=None,
    )
