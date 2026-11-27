"""Persistent, recipient-scoped account notifications."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from inventory_order.models.base import Base, utc_now_naive


class Notification(Base):
    """A durable notification visible only to its intended account."""

    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('user_order_status', 'admin_new_order', 'admin_low_stock')",
            name="ck_notifications_kind",
        ),
        CheckConstraint(
            "length(trim(title)) BETWEEN 1 AND 80",
            name="ck_notifications_title_length",
        ),
        CheckConstraint(
            "length(trim(message)) BETWEEN 1 AND 500",
            name="ck_notifications_message_length",
        ),
        Index("ix_notifications_recipient_created", "recipient_user_id", "created_at"),
        Index("ix_notifications_recipient_read", "recipient_user_id", "read_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    recipient_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
    )
    kind: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(80))
    message: Mapped[str] = mapped_column(Text)
    order_id: Mapped[int | None] = mapped_column(
        ForeignKey("orders.id", ondelete="SET NULL"),
        default=None,
    )
    product_id: Mapped[int | None] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL"),
        default=None,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False),
        default_factory=utc_now_naive,
        init=False,
    )
    read_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=False),
        default=None,
    )
