"""Supplier stock receipt headers and immutable product quantity snapshots."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from inventory_order.models.base import Base, utc_now_naive


class StockReceipt(Base):
    """One completed delivery received from a supplier."""

    __tablename__ = "stock_receipts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    supplier_id: Mapped[int] = mapped_column(
        ForeignKey("suppliers.id", ondelete="RESTRICT"),
        index=True,
    )
    receipt_number: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    supplier_name_snapshot: Mapped[str] = mapped_column(String(120))
    received_by_username_snapshot: Mapped[str] = mapped_column(String(64))
    reference_number: Mapped[str | None] = mapped_column(String(100), default=None)
    notes: Mapped[str | None] = mapped_column(Text, default=None)
    received_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        default=None,
        index=True,
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False),
        default_factory=utc_now_naive,
        init=False,
        index=True,
    )


class StockReceiptItem(Base):
    """One received product line with quantity and stock-before/after snapshots."""

    __tablename__ = "stock_receipt_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_stock_receipt_items_quantity_positive"),
        CheckConstraint("stock_before >= 0", name="ck_stock_receipt_items_before_nonnegative"),
        CheckConstraint("stock_after >= 0", name="ck_stock_receipt_items_after_nonnegative"),
        CheckConstraint(
            "stock_after - stock_before = quantity",
            name="ck_stock_receipt_items_stock_matches_quantity",
        ),
        UniqueConstraint("receipt_id", "product_id", name="uq_stock_receipt_items_product"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    receipt_id: Mapped[int] = mapped_column(
        ForeignKey("stock_receipts.id", ondelete="RESTRICT"),
        index=True,
    )
    sku_snapshot: Mapped[str] = mapped_column(String(32))
    product_name_snapshot: Mapped[str] = mapped_column(String(120))
    quantity: Mapped[int] = mapped_column(Integer)
    stock_before: Mapped[int] = mapped_column(Integer)
    stock_after: Mapped[int] = mapped_column(Integer)
    product_id: Mapped[int | None] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL"),
        default=None,
        index=True,
    )
