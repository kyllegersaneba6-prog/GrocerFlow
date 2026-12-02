"""Admin receipt tracking and stock restoration for approved customer returns."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from inventory_order.models import (
    Order,
    OrderItem,
    OrderReturnReceipt,
    OrderReturnReceiptItem,
    OrderReturnRequest,
    Product,
)
from inventory_order.services.catalog import MAX_STORED_INTEGER
from inventory_order.services.order_returns import (
    InvalidReturnReceiptError,
    ReturnReceiptNotAllowedError,
    ReturnRequestNotFoundError,
)
from inventory_order.services.stock_history import record_stock_movement


@dataclass(frozen=True, slots=True)
class ReturnReceiptHistoryEntry:
    receipt_id: int
    received_at: datetime
    received_by_username: str
    items_summary: str


@dataclass(frozen=True, slots=True)
class ReturnReceiptSummary:
    request_id: int
    order_id: int
    received_quantity: int
    expected_quantity: int
    return_complete: bool
    receipt_history: tuple[ReturnReceiptHistoryEntry, ...]


@dataclass(frozen=True, slots=True)
class ReturnReceivableItemEntry:
    order_item_id: int
    sku: str
    name: str
    ordered_quantity: int
    previously_received: int
    remaining_quantity: int


@dataclass(frozen=True, slots=True)
class ReturnReceiptDraft:
    request_id: int
    order_number: str
    items: tuple[ReturnReceivableItemEntry, ...]


@dataclass(frozen=True, slots=True)
class ReturnReceiptLineInput:
    order_item_id: int
    quantity_received: int
    quantity_restocked: int


@dataclass(frozen=True, slots=True)
class ReturnReceiptOutcome:
    request_id: int
    order_id: int
    order_number: str
    receipt_id: int
    received_units: int
    restocked_units: int
    total_received_units: int
    total_expected_units: int
    return_complete: bool


@dataclass(slots=True)
class _ReceiptHistoryBuilder:
    received_at: datetime
    received_by_username: str
    items: list[str]


async def get_return_receipt_summaries(
    session: AsyncSession,
    *,
    request_ids: Sequence[int],
) -> dict[int, ReturnReceiptSummary]:
    """Build receipt progress and audit history for authorized Admin requests."""
    if not request_ids:
        return {}

    requests_result = await session.execute(
        select(OrderReturnRequest.id, OrderReturnRequest.order_id).where(
            OrderReturnRequest.id.in_(request_ids)
        )
    )
    requests = list(requests_result.all())
    if not requests:
        return {}

    request_to_order = {request_id: order_id for request_id, order_id in requests}
    order_ids = set(request_to_order.values())
    expected_result = await session.execute(
        select(OrderItem.order_id, func.sum(OrderItem.quantity))
        .where(OrderItem.order_id.in_(order_ids))
        .group_by(OrderItem.order_id)
    )
    expected_by_order = {
        order_id: int(quantity) for order_id, quantity in expected_result.all()
    }
    received_result = await session.execute(
        select(
            OrderReturnReceipt.request_id,
            func.sum(OrderReturnReceiptItem.quantity_received),
        )
        .join(
            OrderReturnReceiptItem,
            OrderReturnReceiptItem.receipt_id == OrderReturnReceipt.id,
        )
        .where(OrderReturnReceipt.request_id.in_(request_ids))
        .group_by(OrderReturnReceipt.request_id)
    )
    received_by_request = {
        request_id: int(quantity) for request_id, quantity in received_result.all()
    }
    history_result = await session.execute(
        select(
            OrderReturnReceipt.request_id,
            OrderReturnReceipt.id,
            OrderReturnReceipt.received_at,
            OrderReturnReceipt.received_by_username_snapshot,
            OrderReturnReceiptItem.name_snapshot,
            OrderReturnReceiptItem.sku_snapshot,
            OrderReturnReceiptItem.quantity_received,
            OrderReturnReceiptItem.quantity_restocked,
        )
        .join(
            OrderReturnReceiptItem,
            OrderReturnReceiptItem.receipt_id == OrderReturnReceipt.id,
        )
        .where(OrderReturnReceipt.request_id.in_(request_ids))
        .order_by(
            OrderReturnReceipt.request_id,
            OrderReturnReceipt.received_at,
            OrderReturnReceipt.id,
            OrderReturnReceiptItem.id,
        )
    )
    builders: dict[int, dict[int, _ReceiptHistoryBuilder]] = {}
    for (
        request_id,
        receipt_id,
        received_at,
        received_by,
        item_name,
        item_sku,
        quantity_received,
        quantity_restocked,
    ) in history_result.all():
        receipt_builders = builders.setdefault(request_id, {})
        builder = receipt_builders.setdefault(
            receipt_id,
            _ReceiptHistoryBuilder(received_at, received_by, []),
        )
        not_restocked = quantity_received - quantity_restocked
        builder.items.append(
            f"{quantity_received} × {item_name} (SKU {item_sku}); "
            f"{quantity_restocked} restocked, {not_restocked} not restocked"
        )

    summaries: dict[int, ReturnReceiptSummary] = {}
    for request_id, order_id in requests:
        expected_quantity = expected_by_order.get(order_id, 0)
        received_quantity = received_by_request.get(request_id, 0)
        summaries[request_id] = ReturnReceiptSummary(
            request_id=request_id,
            order_id=order_id,
            received_quantity=received_quantity,
            expected_quantity=expected_quantity,
            return_complete=(
                expected_quantity > 0 and received_quantity >= expected_quantity
            ),
            receipt_history=tuple(
                ReturnReceiptHistoryEntry(
                    receipt_id=receipt_id,
                    received_at=builder.received_at,
                    received_by_username=builder.received_by_username,
                    items_summary="\n".join(builder.items),
                )
                for receipt_id, builder in builders.get(request_id, {}).items()
            ),
        )
    return summaries


async def get_return_receipt_draft(
    session: AsyncSession,
    *,
    request_id: int,
) -> ReturnReceiptDraft:
    """Return the unreceived quantities for one approved return request."""
    if isinstance(request_id, bool) or not isinstance(request_id, int) or request_id < 1:
        raise ReturnRequestNotFoundError("That return/refund request was not found.")

    request_result = await session.execute(
        select(OrderReturnRequest, Order.order_number)
        .join(Order, Order.id == OrderReturnRequest.order_id)
        .where(OrderReturnRequest.id == request_id)
    )
    request_row = request_result.one_or_none()
    if request_row is None:
        raise ReturnRequestNotFoundError("That return/refund request was not found.")
    request, order_number = request_row
    if request.status != "approved":
        raise ReturnReceiptNotAllowedError(
            "Only an approved return/refund request can receive returned items."
        )

    order_items_result = await session.scalars(
        select(OrderItem)
        .where(OrderItem.order_id == request.order_id)
        .order_by(OrderItem.id)
    )
    order_items = list(order_items_result.all())
    if not order_items:
        raise ReturnReceiptNotAllowedError("This order has no items to receive.")

    prior_result = await session.execute(
        select(
            OrderReturnReceiptItem.order_item_id,
            func.sum(OrderReturnReceiptItem.quantity_received),
        )
        .join(
            OrderReturnReceipt,
            OrderReturnReceipt.id == OrderReturnReceiptItem.receipt_id,
        )
        .where(OrderReturnReceipt.request_id == request_id)
        .group_by(OrderReturnReceiptItem.order_item_id)
    )
    received_by_item = {
        order_item_id: int(quantity) for order_item_id, quantity in prior_result.all()
    }
    items = tuple(
        ReturnReceivableItemEntry(
            order_item_id=item.id,
            sku=item.sku_snapshot,
            name=item.name_snapshot,
            ordered_quantity=item.quantity,
            previously_received=received_by_item.get(item.id, 0),
            remaining_quantity=item.quantity - received_by_item.get(item.id, 0),
        )
        for item in order_items
        if item.quantity - received_by_item.get(item.id, 0) > 0
    )
    if not items:
        raise ReturnReceiptNotAllowedError("All items for this return were already received.")
    return ReturnReceiptDraft(
        request_id=request.id,
        order_number=order_number,
        items=items,
    )


async def record_return_receipt(
    session: AsyncSession,
    *,
    request_id: int,
    lines: Sequence[ReturnReceiptLineInput],
    received_by_user_id: int,
    received_by_username: str,
) -> ReturnReceiptOutcome:
    """Record returned units and restock only the units approved as saleable."""
    if isinstance(request_id, bool) or not isinstance(request_id, int) or request_id < 1:
        raise ReturnRequestNotFoundError("That return/refund request was not found.")
    if (
        isinstance(received_by_user_id, bool)
        or not isinstance(received_by_user_id, int)
        or received_by_user_id < 1
        or not isinstance(received_by_username, str)
        or not 1 <= len(received_by_username.strip()) <= 64
    ):
        raise InvalidReturnReceiptError("The receiving Admin account is invalid.")
    if not isinstance(lines, Sequence) or isinstance(lines, (str, bytes)) or not lines:
        raise InvalidReturnReceiptError("Enter at least one quantity received.")

    request = await session.scalar(
        select(OrderReturnRequest)
        .where(OrderReturnRequest.id == request_id)
        .with_for_update()
    )
    if request is None:
        raise ReturnRequestNotFoundError("That return/refund request was not found.")
    if request.status != "approved":
        raise ReturnReceiptNotAllowedError(
            "Only an approved return/refund request can receive returned items."
        )

    order = await session.scalar(
        select(Order).where(Order.id == request.order_id).with_for_update()
    )
    if order is None or order.is_cancelled:
        raise ReturnReceiptNotAllowedError("This order cannot receive returned items.")

    order_items_result = await session.scalars(
        select(OrderItem)
        .where(OrderItem.order_id == order.id)
        .order_by(OrderItem.id)
        .with_for_update()
    )
    order_items = list(order_items_result.all())
    items_by_id = {item.id: item for item in order_items}
    if not items_by_id:
        raise ReturnReceiptNotAllowedError("This order has no items to receive.")

    prior_result = await session.execute(
        select(
            OrderReturnReceiptItem.order_item_id,
            func.sum(OrderReturnReceiptItem.quantity_received),
        )
        .join(
            OrderReturnReceipt,
            OrderReturnReceipt.id == OrderReturnReceiptItem.receipt_id,
        )
        .where(OrderReturnReceipt.request_id == request_id)
        .group_by(OrderReturnReceiptItem.order_item_id)
    )
    received_by_item = {
        order_item_id: int(quantity) for order_item_id, quantity in prior_result.all()
    }
    expected_units = sum(item.quantity for item in order_items)
    previous_units = sum(received_by_item.values())
    if previous_units >= expected_units:
        raise ReturnReceiptNotAllowedError("All items for this return were already received.")

    selected_lines: list[tuple[OrderItem, int, int]] = []
    seen_order_item_ids: set[int] = set()
    for line in lines:
        if not isinstance(line, ReturnReceiptLineInput):
            raise InvalidReturnReceiptError("Return item quantities are invalid.")
        if (
            isinstance(line.order_item_id, bool)
            or not isinstance(line.order_item_id, int)
            or line.order_item_id < 1
            or isinstance(line.quantity_received, bool)
            or not isinstance(line.quantity_received, int)
            or isinstance(line.quantity_restocked, bool)
            or not isinstance(line.quantity_restocked, int)
        ):
            raise InvalidReturnReceiptError("Return item quantities must be whole numbers.")
        if line.order_item_id in seen_order_item_ids:
            raise InvalidReturnReceiptError("Each order item can appear only once per receipt.")
        seen_order_item_ids.add(line.order_item_id)
        item = items_by_id.get(line.order_item_id)
        if item is None:
            raise InvalidReturnReceiptError("A selected product does not belong to this order.")
        remaining_quantity = item.quantity - received_by_item.get(item.id, 0)
        if not 1 <= line.quantity_received <= remaining_quantity:
            raise InvalidReturnReceiptError(
                f"Received quantity for {item.name_snapshot} must be between 1 and "
                f"{remaining_quantity}."
            )
        if not 0 <= line.quantity_restocked <= line.quantity_received:
            raise InvalidReturnReceiptError(
                f"Restock quantity for {item.name_snapshot} cannot exceed the received quantity."
            )
        selected_lines.append((item, line.quantity_received, line.quantity_restocked))
    if not selected_lines:
        raise InvalidReturnReceiptError("Enter at least one quantity received.")

    restock_product_ids = {
        item.product_id
        for item, _received, restocked in selected_lines
        if restocked > 0
    }
    if restock_product_ids:
        products_result = await session.scalars(
            select(Product)
            .where(Product.id.in_(restock_product_ids))
            .with_for_update()
        )
        products = {product.id: product for product in products_result.all()}
    else:
        products = {}
    if len(products) != len(restock_product_ids):
        raise InvalidReturnReceiptError("A product could not be found for restocking.")

    for item, _received, restocked in selected_lines:
        if restocked > 0 and products[item.product_id].stock > MAX_STORED_INTEGER - restocked:
            raise InvalidReturnReceiptError(
                f"Restocking {item.name_snapshot} would exceed the supported stock limit."
            )

    receipt = OrderReturnReceipt(
        request_id=request.id,
        received_by_user_id=received_by_user_id,
        received_by_username_snapshot=received_by_username.strip(),
    )
    session.add(receipt)
    await session.flush()

    received_units = 0
    restocked_units = 0
    for item, quantity_received, quantity_restocked in selected_lines:
        session.add(
            OrderReturnReceiptItem(
                receipt_id=receipt.id,
                order_item_id=item.id,
                sku_snapshot=item.sku_snapshot,
                name_snapshot=item.name_snapshot,
                quantity_received=quantity_received,
                quantity_restocked=quantity_restocked,
            )
        )
        received_units += quantity_received
        restocked_units += quantity_restocked
        if quantity_restocked == 0:
            continue
        product = products[item.product_id]
        stock_before = product.stock
        product.stock += quantity_restocked
        await record_stock_movement(
            session,
            product=product,
            stock_before=stock_before,
            stock_after=product.stock,
            reason=f"Customer return received for order {order.order_number}",
            movement_type="adjustment",
            actor_user_id=received_by_user_id,
            actor_username=received_by_username,
            order_id=order.id,
            order_number=order.order_number,
        )
    await session.flush()

    total_received_units = previous_units + received_units
    return ReturnReceiptOutcome(
        request_id=request.id,
        order_id=order.id,
        order_number=order.order_number,
        receipt_id=receipt.id,
        received_units=received_units,
        restocked_units=restocked_units,
        total_received_units=total_received_units,
        total_expected_units=expected_units,
        return_complete=total_received_units == expected_units,
    )
