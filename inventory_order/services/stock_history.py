"""Validated helpers for recording and reading stock movement history."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from inventory_order.models import StockMovement
from inventory_order.models.product import Product

MAX_REASON_LENGTH = 500
MOVEMENT_TYPES = {"initial", "adjustment", "sale"}


class StockMovementValidationError(ValueError):
    """Raised when a stock movement lacks a valid reason or audit context."""


async def record_stock_movement(
    session: AsyncSession,
    *,
    product: Product,
    stock_before: int,
    stock_after: int,
    reason: str,
    movement_type: str,
    actor_user_id: int,
    actor_username: str,
    order_id: int | None = None,
    order_number: str | None = None,
) -> StockMovement | None:
    """Stage an audit row using persisted product snapshots in the caller's transaction."""
    if product.id is None:
        raise StockMovementValidationError("Save the product before recording stock history.")
    if (
        isinstance(stock_before, bool)
        or not isinstance(stock_before, int)
        or stock_before < 0
        or isinstance(stock_after, bool)
        or not isinstance(stock_after, int)
        or stock_after < 0
    ):
        raise StockMovementValidationError("Stock movement quantities are invalid.")
    if stock_before == stock_after:
        return None
    if movement_type not in MOVEMENT_TYPES:
        raise StockMovementValidationError("Stock movement type is invalid.")
    if not isinstance(reason, str) or not reason.strip():
        raise StockMovementValidationError("Enter a reason for changing stock.")
    normalized_reason = reason.strip()
    if len(normalized_reason) > MAX_REASON_LENGTH:
        raise StockMovementValidationError(
            f"Stock movement reason cannot exceed {MAX_REASON_LENGTH} characters."
        )
    if (
        isinstance(actor_user_id, bool)
        or not isinstance(actor_user_id, int)
        or actor_user_id < 1
        or not isinstance(actor_username, str)
        or not actor_username.strip()
        or len(actor_username) > 64
    ):
        raise StockMovementValidationError("The account recording this change is invalid.")
    if movement_type == "sale" and (order_id is None or not order_number):
        raise StockMovementValidationError("A sale movement must reference its order.")

    movement = StockMovement(
        sku_snapshot=product.sku,
        product_name_snapshot=product.name,
        quantity_delta=stock_after - stock_before,
        stock_before=stock_before,
        stock_after=stock_after,
        reason=normalized_reason,
        movement_type=movement_type,
        actor_username_snapshot=actor_username.strip(),
        product_id=product.id,
        actor_user_id=actor_user_id,
        order_id=order_id,
        order_number_snapshot=order_number,
    )
    session.add(movement)
    await session.flush()
    return movement


async def list_recent_stock_movements(
    session: AsyncSession,
    *,
    limit: int = 200,
) -> list[StockMovement]:
    """Return the latest stock changes, preserving their original snapshots."""
    result = await session.scalars(
        select(StockMovement)
        .order_by(StockMovement.created_at.desc(), StockMovement.id.desc())
        .limit(limit)
    )
    return list(result.all())
