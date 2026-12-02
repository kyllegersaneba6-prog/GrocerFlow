"""Append-only records of approved customer returns received by Admins."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from inventory_order.models.base import Base, utc_now_naive


class OrderReturnReceipt(Base):
    """One Admin receiving event; partial returns may have multiple receipts."""

    __tablename__ = "order_return_receipts"
    __table_args__ = (
        CheckConstraint(
            "length(trim(received_by_username_snapshot)) BETWEEN 1 AND 64",
            name="ck_order_return_receipts_actor_length",
        ),
        Index(
            "ix_order_return_receipts_request_received",
            "request_id",
            "received_at",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    request_id: Mapped[int] = mapped_column(
        ForeignKey("order_return_requests.id", ondelete="RESTRICT"),
    )
    received_by_username_snapshot: Mapped[str] = mapped_column(String(64))
    received_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        default=None,
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False),
        default_factory=utc_now_naive,
        init=False,
    )


class OrderReturnReceiptItem(Base):
    """Received quantity and saleable quantity for one order line in a receipt."""

    __tablename__ = "order_return_receipt_items"
    __table_args__ = (
        CheckConstraint(
            "quantity_received > 0",
            name="ck_order_return_receipt_items_received_positive",
        ),
        CheckConstraint(
            "quantity_restocked >= 0",
            name="ck_order_return_receipt_items_restocked_nonnegative",
        ),
        CheckConstraint(
            "quantity_restocked <= quantity_received",
            name="ck_order_return_receipt_items_restocked_not_above_received",
        ),
        UniqueConstraint(
            "receipt_id",
            "order_item_id",
            name="uq_order_return_receipt_items_receipt_order_item",
        ),
        Index("ix_order_return_receipt_items_order_item", "order_item_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    receipt_id: Mapped[int] = mapped_column(
        ForeignKey("order_return_receipts.id", ondelete="RESTRICT"),
    )
    order_item_id: Mapped[int] = mapped_column(
        ForeignKey("order_items.id", ondelete="RESTRICT"),
    )
    sku_snapshot: Mapped[str] = mapped_column(String(32))
    name_snapshot: Mapped[str] = mapped_column(String(120))
    quantity_received: Mapped[int] = mapped_column(Integer)
    quantity_restocked: Mapped[int] = mapped_column(Integer)
