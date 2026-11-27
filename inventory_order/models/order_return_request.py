"""Persisted User return/refund requests and Admin decisions."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from inventory_order.models.base import Base, utc_now_naive


class OrderReturnRequest(Base):
    """One recorded return/refund request per completed order.

    This model records the request and Admin decision only. It does not move
    money or restock products because the application has no payment or returns
    receiving integration.
    """

    __tablename__ = "order_return_requests"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name="ck_order_return_requests_status",
        ),
        CheckConstraint(
            "length(trim(reason)) BETWEEN 10 AND 1000",
            name="ck_order_return_requests_reason_length",
        ),
        CheckConstraint(
            "admin_note IS NULL OR length(admin_note) <= 1000",
            name="ck_order_return_requests_admin_note_length",
        ),
        UniqueConstraint("order_id", name="uq_order_return_requests_order_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="RESTRICT"),
    )
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    admin_note: Mapped[str | None] = mapped_column(Text, default=None)
    reviewed_by_username_snapshot: Mapped[str | None] = mapped_column(
        String(64),
        default=None,
    )
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False),
        default_factory=utc_now_naive,
        init=False,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=False),
        default=None,
    )
