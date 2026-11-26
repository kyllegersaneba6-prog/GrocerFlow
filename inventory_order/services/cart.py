"""Server-authoritative catalog queries and session cart calculations."""

from __future__ import annotations

import re
from dataclasses import dataclass
from collections.abc import Mapping

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from inventory_order.models import Product
from inventory_order.services.catalog import MAX_STORED_INTEGER


class CartError(ValueError):
    """Base class for safe cart validation messages."""


class ProductUnavailableError(CartError):
    """Raised when a product is archived, missing, or has no available stock."""


class CartQuantityError(CartError):
    """Raised for malformed or nonpositive cart quantities."""


class StockLimitError(CartError):
    """Raised when requested quantity exceeds current database stock."""


@dataclass(frozen=True, slots=True)
class CartLine:
    """A refreshed cart line whose price and name came from the Product row."""

    product_id: int
    sku: str
    name: str
    category: str | None
    price_centavos: int
    quantity: int
    available_stock: int
    line_total_centavos: int


@dataclass(frozen=True, slots=True)
class CartAdjustment:
    """A server-side correction made while refreshing an existing cart."""

    product_id: int
    product_name: str
    message: str


@dataclass(frozen=True, slots=True)
class CartSnapshot:
    """Current cart rows, authoritative total, and normalized private quantities."""

    lines: tuple[CartLine, ...]
    subtotal_centavos: int
    normalized_quantities: dict[int, int]
    adjustments: tuple[CartAdjustment, ...]


_QUANTITY_PATTERN = re.compile(r"^[0-9]+$")


def parse_quantity(value: str) -> int:
    """Parse a user-entered quantity as a positive whole number."""
    stripped = value.strip() if isinstance(value, str) else ""
    if (
        not stripped
        or len(stripped) > 18
        or not _QUANTITY_PATTERN.fullmatch(stripped)
    ):
        raise CartQuantityError("Quantity must be a whole number greater than zero.")
    quantity = int(stripped)
    if quantity < 1:
        raise CartQuantityError("Quantity must be at least 1.")
    return quantity


def validate_quantity(quantity: int) -> None:
    """Validate a server-side integer quantity; booleans are not quantities."""
    if (
        isinstance(quantity, bool)
        or not isinstance(quantity, int)
        or quantity < 1
        or quantity > MAX_STORED_INTEGER
    ):
        raise CartQuantityError("Quantity must be a whole number greater than zero.")


async def list_available_products(session: AsyncSession) -> list[Product]:
    """Return only currently active products with positive database stock."""
    result = await session.scalars(
        select(Product)
        .where(Product.is_active.is_(True), Product.stock > 0)
        .order_by(Product.name, Product.sku)
    )
    return list(result.all())


async def get_available_product(
    session: AsyncSession,
    *,
    product_id: int,
) -> Product:
    """Re-fetch an active, in-stock product before applying a cart action."""
    if isinstance(product_id, bool) or not isinstance(product_id, int) or product_id < 1:
        raise ProductUnavailableError("That product is no longer available.")
    product = await session.get(Product, product_id)
    if product is None or not product.is_active or product.stock < 1:
        raise ProductUnavailableError("That product is no longer available.")
    return product


def ensure_within_stock(quantity: int, *, available_stock: int) -> None:
    """Reject nonpositive quantities and values beyond the latest product stock."""
    validate_quantity(quantity)
    if (
        isinstance(available_stock, bool)
        or not isinstance(available_stock, int)
        or available_stock < 0
        or available_stock > MAX_STORED_INTEGER
    ):
        raise ProductUnavailableError("Current product availability could not be checked.")
    if available_stock < 1:
        raise ProductUnavailableError("That product is no longer available.")
    if quantity > available_stock:
        raise StockLimitError(f"Only {available_stock} unit(s) are currently available.")


async def build_cart_snapshot(
    session: AsyncSession,
    quantities: Mapping[int, int],
) -> CartSnapshot:
    """Requery products and calculate current-price totals using integer centavos."""
    valid_ids = [
        product_id
        for product_id in quantities
        if isinstance(product_id, int) and not isinstance(product_id, bool) and product_id > 0
    ]
    products_by_id: dict[int, Product] = {}
    if valid_ids:
        result = await session.scalars(
            select(Product).where(Product.id.in_(valid_ids))
        )
        products_by_id = {product.id: product for product in result.all()}

    lines: list[CartLine] = []
    normalized: dict[int, int] = {}
    adjustments: list[CartAdjustment] = []
    subtotal_centavos = 0

    for product_id, requested_quantity in quantities.items():
        if (
            isinstance(product_id, bool)
            or not isinstance(product_id, int)
            or product_id < 1
        ):
            continue
        product = products_by_id.get(product_id)
        if product is None or not product.is_active or product.stock < 1:
            adjustments.append(
                CartAdjustment(
                    product_id=product_id,
                    product_name=product.name if product is not None else "Unavailable product",
                    message="This product is no longer available and was removed from the cart.",
                )
            )
            continue
        try:
            validate_quantity(requested_quantity)
        except CartQuantityError:
            adjustments.append(
                CartAdjustment(
                    product_id=product_id,
                    product_name=product.name,
                    message="An invalid quantity was removed from the cart.",
                )
            )
            continue

        quantity = min(requested_quantity, product.stock)
        if quantity != requested_quantity:
            adjustments.append(
                CartAdjustment(
                    product_id=product_id,
                    product_name=product.name,
                    message=(
                        f"{product.name} quantity was reduced to {product.stock}; "
                        "current stock changed."
                    ),
                )
            )
        normalized[product_id] = quantity
        line_total = product.price_centavos * quantity
        subtotal_centavos += line_total
        lines.append(
            CartLine(
                product_id=product.id,
                sku=product.sku,
                name=product.name,
                category=product.category,
                price_centavos=product.price_centavos,
                quantity=quantity,
                available_stock=product.stock,
                line_total_centavos=line_total,
            )
        )

    lines.sort(key=lambda line: (line.name.casefold(), line.sku))
    return CartSnapshot(
        lines=tuple(lines),
        subtotal_centavos=subtotal_centavos,
        normalized_quantities=normalized,
        adjustments=tuple(adjustments),
    )
