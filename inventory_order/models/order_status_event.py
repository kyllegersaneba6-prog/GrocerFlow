"""Immutable order status changes with actor and timestamp snapshots."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from inventory_order.models.base import Base, utc_now_naive


class OrderStatusEvent(Base):
    """One status transition recorded in the same transaction as its change."""

    __tablename__ = "order_status_events"
    __table_args__ = (
        Index("ix_order_status_events_order_changed_at", "order_id", "changed_at"),
        CheckConstraint(
            "status IN ('pending', 'processing', 'completed', 'cancelled')",
            name="ck_order_status_events_status",
        ),
        CheckConstraint(
            "actor_role IN ('admin', 'user', 'system')",
            name="ck_order_status_events_actor_role",
        ),
        CheckConstraint(
            "length(trim(actor_username_snapshot)) BETWEEN 1 AND 64",
            name="ck_order_status_events_actor_name_length",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="RESTRICT"),
    )
    status: Mapped[str] = mapped_column(String(16))
    actor_username_snapshot: Mapped[str] = mapped_column(String(64))
    actor_role: Mapped[str] = mapped_column(String(16))
    actor_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        default=None,
    )
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False),
        default_factory=utc_now_naive,
        init=False,
    )
