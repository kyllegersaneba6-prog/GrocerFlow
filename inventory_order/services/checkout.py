"""Atomic, idempotent checkout and server-authoritative stock decrement."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Mapping

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from inventory_order.models import Order, OrderItem, Product, User
from inventory_order.models.base import utc_now_naive
from inventory_order.services.catalog import MAX_STORED_INTEGER
from inventory_order.services.stock_history import record_stock_movement
from inventory_order.services.order_status_history import record_order_status_event
from inventory_order.services.notifications import (
    notify_admins_low_stock_transition,
    notify_admins_new_order,
)


class CheckoutError(ValueError):
    """Base error with safe feedback for an order submission."""


class EmptyCartError(CheckoutError):
    """Raised when no cart lines are available for an initial checkout."""


class InvalidCheckoutError(CheckoutError):
    """Raised for malformed server-side checkout inputs."""


class ProductUnavailableError(CheckoutError):
    """Raised when a product is missing or no longer active."""


class InsufficientStockError(CheckoutError):
    """Raised when current product stock cannot satisfy the cart quantity."""


class CheckoutPriceChangedError(CheckoutError):
    """Raised when a product price differs from the server-side confirmed quote."""

    def __init__(
        self,
        *,
        product_id: int,
        product_name: str,
        expected_price_centavos: int,
        current_price_centavos: int,
    ) -> None:
        self.product_id = product_id
        self.product_name = product_name
        self.expected_price_centavos = expected_price_centavos
        self.current_price_centavos = current_price_centavos
        super().__init__(f"The price for {product_name} changed. Review the new total.")


class CheckoutKeyConflictError(CheckoutError):
    """Raised if an idempotency key is unexpectedly bound to another user."""


@dataclass(frozen=True, slots=True)
class CheckoutLineResult:
    product_id: int
    sku_snapshot: str
    name_snapshot: str
    unit_price_centavos: int
    quantity: int
    line_total_centavos: int


@dataclass(frozen=True, slots=True)
class CheckoutResult:
    order_id: int
    order_number: str
    user_id: int
    total_centavos: int
    created_at: datetime
    items: tuple[CheckoutLineResult, ...]
    idempotent: bool = False


def new_checkout_key() -> str:
    """Create a random server-side idempotency key for one checkout attempt."""
    return uuid.uuid4().hex


def _new_order_number() -> str:
    """Create a nonsecret, collision-resistant order reference within 32 chars."""
    return f"O{uuid.uuid4().hex[:31].upper()}"


def _validate_inputs(
    *,
    user_id: int,
    quantities: Mapping[int, int],
    expected_prices: Mapping[int, int],
    checkout_key: str,
) -> list[tuple[int, int, int]]:
    if (
        isinstance(user_id, bool)
        or not isinstance(user_id, int)
        or user_id < 1
        or user_id > MAX_STORED_INTEGER
    ):
        raise InvalidCheckoutError("Sign in again before placing an order.")
    if not isinstance(checkout_key, str) or not checkout_key or len(checkout_key) > 64:
        raise InvalidCheckoutError("Checkout could not be verified. Please try again.")
    if not isinstance(quantities, Mapping) or not isinstance(expected_prices, Mapping):
        raise InvalidCheckoutError("Cart details are invalid. Review your cart and try again.")
    if not quantities:
        raise EmptyCartError("Your cart is empty.")
    if set(quantities) != set(expected_prices):
        raise InvalidCheckoutError("Cart details changed. Review your cart and try again.")

    lines: list[tuple[int, int, int]] = []
    for product_id, quantity in quantities.items():
        price = expected_prices.get(product_id)
        if (
            isinstance(product_id, bool)
            or not isinstance(product_id, int)
            or product_id < 1
            or isinstance(quantity, bool)
            or not isinstance(quantity, int)
            or quantity < 1
            or quantity > MAX_STORED_INTEGER
            or isinstance(price, bool)
            or not isinstance(price, int)
            or price < 0
            or price > MAX_STORED_INTEGER
        ):
            raise InvalidCheckoutError("Cart details are invalid. Review your cart and try again.")
        lines.append((product_id, quantity, price))
    return sorted(lines, key=lambda line: line[0])


async def _receipt_for_existing_order(
    session: AsyncSession,
    order: Order,
    *,
    expected_user_id: int,
) -> CheckoutResult:
    if order.user_id != expected_user_id:
        raise CheckoutKeyConflictError("Checkout could not be verified. Please try again.")
    item_result = await session.scalars(
        select(OrderItem)
        .where(OrderItem.order_id == order.id)
        .order_by(OrderItem.id)
    )
    items = tuple(
        CheckoutLineResult(
            product_id=item.product_id,
            sku_snapshot=item.sku_snapshot,
            name_snapshot=item.name_snapshot,
            unit_price_centavos=item.unit_price_centavos,
            quantity=item.quantity,
            line_total_centavos=item.line_total_centavos,
        )
        for item in item_result.all()
    )
    return CheckoutResult(
        order_id=order.id,
        order_number=order.order_number,
        user_id=order.user_id,
        total_centavos=order.total_centavos,
        created_at=order.created_at,
        items=items,
        idempotent=True,
    )


async def create_order_from_cart(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    user_id: int,
    quantities: Mapping[int, int],
    expected_prices: Mapping[int, int],
    checkout_key: str,
) -> CheckoutResult:
    """Create one order and decrement all requested stock in a single transaction.

    The idempotency placeholder is the transaction's first write. SQLite therefore
    serializes competing writers before they inspect or decrement stock. Each stock
    decrement is also conditional on current activity, confirmed price, and stock.
    Any error escapes the transaction and rolls back both the placeholder order and
    every stock decrement already performed.
    """
    lines = _validate_inputs(
        user_id=user_id,
        quantities=quantities,
        expected_prices=expected_prices,
        checkout_key=checkout_key,
    )

    try:
        async with session_factory.begin() as session:
            actor = await session.get(User, user_id)
            if actor is None or not actor.is_active or actor.role != "user":
                raise InvalidCheckoutError("Sign in again before placing an order.")
            order = Order(
                user_id=user_id,
                order_number=_new_order_number(),
                total_centavos=0,
                checkout_key=checkout_key,
            )
            session.add(order)
            # Insert first: this acquires SQLite's serialized writer slot and the
            # unique key makes retries of this attempt idempotent.
            await session.flush()
            await record_order_status_event(
                session,
                order_id=order.id,
                status="pending",
                actor_user_id=actor.id,
                actor_username=actor.username,
                actor_role=actor.role,
                changed_at=order.created_at,
            )
            await notify_admins_new_order(
                session,
                order=order,
                customer_username=actor.username,
            )

            total_centavos = 0
            order_lines: list[OrderItem] = []
            for product_id, quantity, expected_price in lines:
                result = await session.execute(
                    update(Product)
                    .where(
                        Product.id == product_id,
                        Product.is_active.is_(True),
                        Product.price_centavos == expected_price,
                        Product.stock >= quantity,
                    )
                    .values(stock=Product.stock - quantity)
                )
                if result.rowcount != 1:
                    product = await session.get(Product, product_id)
                    if product is None or not product.is_active:
                        raise ProductUnavailableError(
                            "A product in your cart is no longer available. Review your cart."
                        )
                    if product.price_centavos != expected_price:
                        raise CheckoutPriceChangedError(
                            product_id=product.id,
                            product_name=product.name,
                            expected_price_centavos=expected_price,
                            current_price_centavos=product.price_centavos,
                        )
                    if product.stock < quantity:
                        raise InsufficientStockError(
                            f"Only {product.stock} unit(s) of {product.name} are currently available."
                        )
                    raise CheckoutError(
                        "A cart item could not be reserved. Review your cart and try again."
                    )

                product = await session.get(Product, product_id, populate_existing=True)
                if product is None:
                    raise ProductUnavailableError(
                        "A product in your cart is no longer available. Review your cart."
                    )
                stock_after = product.stock
                stock_before = stock_after + quantity
                await notify_admins_low_stock_transition(
                    session,
                    product=product,
                    previous_stock=stock_before,
                    previous_threshold=product.low_stock_threshold,
                )
                await record_stock_movement(
                    session,
                    product=product,
                    stock_before=stock_before,
                    stock_after=stock_after,
                    reason=f"Order {order.order_number}",
                    movement_type="sale",
                    actor_user_id=actor.id,
                    actor_username=actor.username,
                    order_id=order.id,
                    order_number=order.order_number,
                )
                line_total = product.price_centavos * quantity
                if (
                    line_total > MAX_STORED_INTEGER
                    or total_centavos > MAX_STORED_INTEGER - line_total
                ):
                    raise CheckoutError(
                        "The order total exceeds the maximum supported amount."
                    )
                total_centavos += line_total
                order_lines.append(
                    OrderItem(
                        order_id=order.id,
                        product_id=product.id,
                        sku_snapshot=product.sku,
                        name_snapshot=product.name,
                        unit_price_centavos=product.price_centavos,
                        quantity=quantity,
                        line_total_centavos=line_total,
                    )
                )

            order.total_centavos = total_centavos
            session.add_all(order_lines)
            await session.flush()
            return CheckoutResult(
                order_id=order.id,
                order_number=order.order_number,
                user_id=order.user_id,
                total_centavos=total_centavos,
                created_at=order.created_at or utc_now_naive(),
                items=tuple(
                    CheckoutLineResult(
                        product_id=item.product_id,
                        sku_snapshot=item.sku_snapshot,
                        name_snapshot=item.name_snapshot,
                        unit_price_centavos=item.unit_price_centavos,
                        quantity=item.quantity,
                        line_total_centavos=item.line_total_centavos,
                    )
                    for item in order_lines
                ),
            )
    except IntegrityError:
        # A second submission can race the first write and hit checkout_key's
        # unique constraint. Resolve only after the failed transaction rolls back.
        async with session_factory() as session:
            existing = await session.scalar(
                select(Order).where(Order.checkout_key == checkout_key)
            )
            if existing is not None:
                return await _receipt_for_existing_order(
                    session,
                    existing,
                    expected_user_id=user_id,
                )
        raise
