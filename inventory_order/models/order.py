"""Order and immutable line-item snapshot models."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column

from inventory_order.models.base import Base, utc_now_naive


class Order(Base):
    """A persisted order record; checkout behavior is implemented later."""

    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'processing', 'completed')",
            name="ck_orders_status",
        ),
        CheckConstraint("total_centavos >= 0", name="ck_orders_total_nonnegative"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        index=True,
    )
    order_number: Mapped[str] = mapped_column(String(32), unique=True)
    total_centavos: Mapped[int] = mapped_column(Integer)
    checkout_key: Mapped[str] = mapped_column(String(64), unique=True)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False),
        default_factory=utc_now_naive,
        init=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False),
        default_factory=utc_now_naive,
        onupdate=utc_now_naive,
        init=False,
    )
    is_cancelled: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=false(),
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=False),
        default=None,
    )
    cancelled_by_username_snapshot: Mapped[str | None] = mapped_column(
        String(64),
        default=None,
    )
    cancelled_by_role: Mapped[str | None] = mapped_column(String(16), default=None)


class OrderItem(Base):
    """One order line with name, SKU, quantity and price snapshots."""

    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint(
            "unit_price_centavos >= 0",
            name="ck_order_items_price_nonnegative",
        ),
        CheckConstraint("quantity > 0", name="ck_order_items_quantity_positive"),
        CheckConstraint(
            "line_total_centavos >= 0",
            name="ck_order_items_total_nonnegative",
        ),
        CheckConstraint(
            "line_total_centavos = unit_price_centavos * quantity",
            name="ck_order_items_total_matches_quantity",
        ),
        UniqueConstraint("order_id", "product_id", name="uq_order_items_order_product"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="RESTRICT"),
        index=True,
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"),
        index=True,
    )
    sku_snapshot: Mapped[str] = mapped_column(String(32))
    name_snapshot: Mapped[str] = mapped_column(String(120))
    unit_price_centavos: Mapped[int] = mapped_column(Integer)
    quantity: Mapped[int] = mapped_column(Integer)
    line_total_centavos: Mapped[int] = mapped_column(Integer)
