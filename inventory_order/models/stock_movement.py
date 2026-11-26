"""Append-only stock movement audit records."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from inventory_order.models.base import Base, utc_now_naive


class StockMovement(Base):
    """One recorded stock change, with snapshots retained for deleted records."""

    __tablename__ = "stock_movements"
    __table_args__ = (
        CheckConstraint(
            "movement_type IN ('initial', 'adjustment', 'sale')",
            name="ck_stock_movements_type",
        ),
        CheckConstraint("quantity_delta != 0", name="ck_stock_movements_nonzero"),
        CheckConstraint("stock_before >= 0", name="ck_stock_movements_before_nonnegative"),
        CheckConstraint("stock_after >= 0", name="ck_stock_movements_after_nonnegative"),
        CheckConstraint(
            "stock_after - stock_before = quantity_delta",
            name="ck_stock_movements_delta_matches_stock",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    sku_snapshot: Mapped[str] = mapped_column(String(32))
    product_name_snapshot: Mapped[str] = mapped_column(String(120))
    quantity_delta: Mapped[int] = mapped_column(Integer)
    stock_before: Mapped[int] = mapped_column(Integer)
    stock_after: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(Text)
    movement_type: Mapped[str] = mapped_column(String(16))
    actor_username_snapshot: Mapped[str] = mapped_column(String(64))
    product_id: Mapped[int | None] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL"),
        default=None,
        index=True,
    )
    actor_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        default=None,
        index=True,
    )
    order_id: Mapped[int | None] = mapped_column(
        ForeignKey("orders.id", ondelete="SET NULL"),
        default=None,
        index=True,
    )
    order_number_snapshot: Mapped[str | None] = mapped_column(String(32), default=None)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False),
        default_factory=utc_now_naive,
        init=False,
        index=True,
    )
