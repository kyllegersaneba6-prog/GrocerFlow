"""Persistent inventory product model."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from inventory_order.models.base import Base, utc_now_naive


class Product(Base):
    """A product with integer-centavo price and nonnegative stock."""

    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint("price_centavos >= 0", name="ck_products_price_nonnegative"),
        CheckConstraint("stock >= 0", name="ck_products_stock_nonnegative"),
        CheckConstraint(
            "low_stock_threshold >= 0",
            name="ck_products_low_threshold_nonnegative",
        ),
        CheckConstraint(
            "over_stock_threshold > low_stock_threshold",
            name="ck_products_threshold_order",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    sku: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    price_centavos: Mapped[int] = mapped_column(Integer)
    stock: Mapped[int] = mapped_column(Integer)
    description: Mapped[str | None] = mapped_column(Text, default=None)
    category: Mapped[str | None] = mapped_column(String(80), default=None)
    low_stock_threshold: Mapped[int] = mapped_column(Integer, default=5)
    over_stock_threshold: Mapped[int] = mapped_column(Integer, default=100)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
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
