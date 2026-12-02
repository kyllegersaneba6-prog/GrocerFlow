"""Validated product administration queries and inventory operations."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from inventory_order.models import OrderItem, Product
from inventory_order.models.base import utc_now_naive
from inventory_order.settings import (
    DEFAULT_LOW_STOCK_THRESHOLD,
    DEFAULT_OVER_STOCK_THRESHOLD,
)

MAX_STORED_INTEGER = (1 << 63) - 1
PRODUCT_CATEGORY_OPTIONS = (
    "Pantry staples",
    "Rice & grains",
    "Canned goods",
    "Pasta & noodles",
    "Cooking oils",
    "Sauces & condiments",
    "Spices & seasonings",
    "Baking supplies",
    "Breakfast & cereals",
    "Bread & bakery",
    "Beverages",
    "Snacks",
    "Confectionery",
    "Dairy",
    "Eggs",
    "Frozen foods",
    "Produce",
    "Meat & seafood",
    "Household",
    "Household & cleaning",
    "Personal care",
    "Baby care",
    "Pet supplies",
    "Health & wellness",
    "Other",
)


class ProductValidationError(ValueError):
    """Raised when product fields violate application rules."""


class DuplicateSKUError(ValueError):
    """Raised when a normalized SKU already exists."""


class ProductNotFoundError(LookupError):
    """Raised when an Admin event references a missing product."""


class StockStatus(StrEnum):
    """Calculated inventory status, not a separately persisted product field."""

    OUT_OF_STOCK = "out_of_stock"
    LOW_STOCK = "low_stock"
    NORMAL = "normal"
    OVER_STOCK = "over_stock"


class ProductRemoval(StrEnum):
    """Result of a remove action, preserving order history when necessary."""

    DELETED = "deleted"
    ARCHIVED = "archived"


@dataclass(frozen=True, slots=True)
class ProductFields:
    sku: str
    name: str
    price_centavos: int
    stock: int
    description: str | None
    category: str | None
    low_stock_threshold: int
    over_stock_threshold: int


_SKU_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9._/-]{0,31}$")


def normalize_sku(sku: str) -> str:
    """Strip surrounding whitespace and normalize a SKU to uppercase."""
    normalized = sku.strip().upper()
    if not _SKU_PATTERN.fullmatch(normalized):
        raise ProductValidationError(
            "SKU must start with a letter or digit and use only letters, digits, '.', '_', '/', or '-'."
        )
    return normalized


def parse_price_to_centavos(value: str) -> int:
    """Parse a PHP amount without binary floats and reject fractions of a centavo."""
    if not isinstance(value, str) or not value.strip():
        raise ProductValidationError("Enter a price in PHP, for example 125.00.")
    normalized = value.strip()
    if len(normalized) > 64:
        raise ProductValidationError("Price is too large to store.")
    try:
        amount = Decimal(normalized)
    except (InvalidOperation, ValueError) as exc:
        raise ProductValidationError("Price must be a valid PHP amount.") from exc
    if not amount.is_finite() or amount < 0:
        raise ProductValidationError("Price must be a finite amount of PHP 0 or more.")
    if amount > Decimal(MAX_STORED_INTEGER) / 100:
        raise ProductValidationError("Price exceeds the maximum supported PHP amount.")
    centavos = amount * 100
    if centavos != centavos.to_integral_value():
        raise ProductValidationError("Price can have no more than two decimal places.")
    return int(centavos)


def parse_nonnegative_integer(value: str, *, field_name: str) -> int:
    """Parse an integer form value and reject decimals, signs below zero, and blanks."""
    normalized = value.strip() if isinstance(value, str) else ""
    if (
        not normalized
        or len(normalized) > 19
        or not re.fullmatch(r"\d+", normalized)
    ):
        raise ProductValidationError(f"{field_name} must be a whole number of 0 or more.")
    parsed = int(normalized)
    if parsed > MAX_STORED_INTEGER:
        raise ProductValidationError(f"{field_name} exceeds the supported maximum.")
    return parsed


def format_price(price_centavos: int) -> str:
    """Format stored integer centavos for display without float conversion."""
    return f"₱{price_centavos // 100:,}.{price_centavos % 100:02d}"


def stock_status(
    stock: int,
    low_stock_threshold: int,
    over_stock_threshold: int,
) -> StockStatus:
    """Calculate exclusive status boundaries from current stock and product thresholds."""
    if (
        isinstance(stock, bool)
        or not isinstance(stock, int)
        or stock < 0
        or stock > MAX_STORED_INTEGER
        or isinstance(low_stock_threshold, bool)
        or not isinstance(low_stock_threshold, int)
        or low_stock_threshold < 0
        or low_stock_threshold > MAX_STORED_INTEGER
        or isinstance(over_stock_threshold, bool)
        or not isinstance(over_stock_threshold, int)
        or over_stock_threshold <= low_stock_threshold
        or over_stock_threshold > MAX_STORED_INTEGER
    ):
        raise ProductValidationError("Stock and thresholds are invalid.")
    if stock == 0:
        return StockStatus.OUT_OF_STOCK
    if stock <= low_stock_threshold:
        return StockStatus.LOW_STOCK
    if stock >= over_stock_threshold:
        return StockStatus.OVER_STOCK
    return StockStatus.NORMAL


def restock_recommendation(
    stock: int,
    low_stock_threshold: int,
    over_stock_threshold: int,
) -> tuple[int, int]:
    """Return a practical restock target and quantity without crossing overstock.

    The suggested target is twice the product's low-stock threshold, with a
    minimum target of one unit and a cap one unit below its overstock threshold.
    """
    stock_status(stock, low_stock_threshold, over_stock_threshold)
    target = min(max(1, low_stock_threshold * 2), over_stock_threshold - 1)
    return target, max(0, target - stock)


def _validated_fields(
    *,
    sku: str,
    name: str,
    price_centavos: int,
    stock: int,
    description: str | None,
    category: str | None,
    low_stock_threshold: int | None,
    over_stock_threshold: int | None,
) -> ProductFields:
    if not isinstance(sku, str) or not isinstance(name, str):
        raise ProductValidationError("SKU and name must be text.")
    if description is not None and not isinstance(description, str):
        raise ProductValidationError("Description must be text.")
    if category is not None and not isinstance(category, str):
        raise ProductValidationError("Category must be text.")
    normalized_sku = normalize_sku(sku)
    normalized_name = name.strip()
    if not normalized_name or len(normalized_name) > 120:
        raise ProductValidationError("Name must contain 1–120 characters.")
    if isinstance(price_centavos, bool) or not isinstance(price_centavos, int):
        raise ProductValidationError("Price must be an integer number of centavos.")
    if price_centavos < 0 or price_centavos > MAX_STORED_INTEGER:
        raise ProductValidationError("Price is outside the supported centavo range.")
    if (
        isinstance(stock, bool)
        or not isinstance(stock, int)
        or stock < 0
        or stock > MAX_STORED_INTEGER
    ):
        raise ProductValidationError("Stock must be a nonnegative integer.")

    low_threshold = (
        DEFAULT_LOW_STOCK_THRESHOLD
        if low_stock_threshold is None
        else low_stock_threshold
    )
    over_threshold = (
        DEFAULT_OVER_STOCK_THRESHOLD
        if over_stock_threshold is None
        else over_stock_threshold
    )
    if (
        isinstance(low_threshold, bool)
        or not isinstance(low_threshold, int)
        or low_threshold < 0
        or low_threshold > MAX_STORED_INTEGER
    ):
        raise ProductValidationError("Low-stock threshold must be a nonnegative integer.")
    if (
        isinstance(over_threshold, bool)
        or not isinstance(over_threshold, int)
        or over_threshold <= low_threshold
        or over_threshold > MAX_STORED_INTEGER
    ):
        raise ProductValidationError(
            "Over-stock threshold must be an integer greater than the low-stock threshold."
        )

    normalized_description = description.strip() if description else None
    if normalized_description == "":
        normalized_description = None
    if normalized_description and len(normalized_description) > 4000:
        raise ProductValidationError("Description cannot exceed 4000 characters.")

    normalized_category = category.strip() if category else None
    if normalized_category == "":
        normalized_category = None
    if normalized_category and len(normalized_category) > 80:
        raise ProductValidationError("Category cannot exceed 80 characters.")

    return ProductFields(
        sku=normalized_sku,
        name=normalized_name,
        price_centavos=price_centavos,
        stock=stock,
        description=normalized_description,
        category=normalized_category,
        low_stock_threshold=low_threshold,
        over_stock_threshold=over_threshold,
    )


async def create_product(
    session: AsyncSession,
    *,
    sku: str,
    name: str,
    price_centavos: int,
    stock: int,
    description: str | None = None,
    category: str | None = None,
    low_stock_threshold: int | None = None,
    over_stock_threshold: int | None = None,
) -> Product:
    """Validate and stage a product insert; transaction ownership stays with caller."""
    fields = _validated_fields(
        sku=sku,
        name=name,
        price_centavos=price_centavos,
        stock=stock,
        description=description,
        category=category,
        low_stock_threshold=low_stock_threshold,
        over_stock_threshold=over_stock_threshold,
    )
    duplicate_id = await session.scalar(
        select(Product.id).where(Product.sku == fields.sku)
    )
    if duplicate_id is not None:
        raise DuplicateSKUError("SKU is already in use.")

    product = Product(
        sku=fields.sku,
        name=fields.name,
        price_centavos=fields.price_centavos,
        stock=fields.stock,
        description=fields.description,
        category=fields.category,
        low_stock_threshold=fields.low_stock_threshold,
        over_stock_threshold=fields.over_stock_threshold,
    )
    session.add(product)
    await session.flush()
    return product


async def update_product(
    session: AsyncSession,
    *,
    product_id: int,
    sku: str,
    name: str,
    price_centavos: int,
    stock: int,
    description: str | None = None,
    category: str | None = None,
    low_stock_threshold: int | None = None,
    over_stock_threshold: int | None = None,
    is_active: bool | None = None,
) -> Product:
    """Validate and apply all editable fields to an existing product."""
    product = await get_product(session, product_id=product_id)
    fields = _validated_fields(
        sku=sku,
        name=name,
        price_centavos=price_centavos,
        stock=stock,
        description=description,
        category=category,
        low_stock_threshold=low_stock_threshold,
        over_stock_threshold=over_stock_threshold,
    )
    duplicate_id = await session.scalar(
        select(Product.id).where(
            Product.sku == fields.sku,
            Product.id != product_id,
        )
    )
    if duplicate_id is not None:
        raise DuplicateSKUError("SKU is already in use.")
    if is_active is not None and not isinstance(is_active, bool):
        raise ProductValidationError("Active must be true or false.")

    product.sku = fields.sku
    product.name = fields.name
    product.price_centavos = fields.price_centavos
    product.stock = fields.stock
    product.description = fields.description
    product.category = fields.category
    product.low_stock_threshold = fields.low_stock_threshold
    product.over_stock_threshold = fields.over_stock_threshold
    if is_active is not None:
        product.is_active = is_active
    product.updated_at = utc_now_naive()
    await session.flush()
    return product


async def set_product_stock(
    session: AsyncSession,
    *,
    product_id: int,
    stock: int,
) -> Product:
    """Set available stock to a validated nonnegative whole number."""
    if (
        isinstance(stock, bool)
        or not isinstance(stock, int)
        or stock < 0
        or stock > MAX_STORED_INTEGER
    ):
        raise ProductValidationError("Stock must be a nonnegative integer.")
    product = await get_product(session, product_id=product_id)
    product.stock = stock
    product.updated_at = utc_now_naive()
    await session.flush()
    return product


async def product_has_order_history(
    session: AsyncSession,
    *,
    product_id: int,
) -> bool:
    """Return whether any persisted order item references the product."""
    return (
        await session.scalar(
            select(OrderItem.id)
            .where(OrderItem.product_id == product_id)
            .limit(1)
        )
    ) is not None


async def remove_product(
    session: AsyncSession,
    *,
    product_id: int,
) -> ProductRemoval:
    """Delete unreferenced products, but archive products with order history."""
    product = await get_product(session, product_id=product_id)
    if await product_has_order_history(session, product_id=product_id):
        product.is_active = False
        product.updated_at = utc_now_naive()
        await session.flush()
        return ProductRemoval.ARCHIVED
    await session.delete(product)
    await session.flush()
    return ProductRemoval.DELETED


async def get_product(session: AsyncSession, *, product_id: int) -> Product:
    """Fetch one product or raise a safe service-level not-found exception."""
    product = await session.get(Product, product_id)
    if product is None:
        raise ProductNotFoundError("Product no longer exists.")
    return product


async def list_products(
    session: AsyncSession,
    *,
    include_inactive: bool = False,
) -> list[Product]:
    """Return products in SKU order, excluding archived products by default."""
    statement = select(Product).order_by(Product.sku)
    if not include_inactive:
        statement = statement.where(Product.is_active.is_(True))
    result = await session.scalars(statement)
    return list(result.all())
