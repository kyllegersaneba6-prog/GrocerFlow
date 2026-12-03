"""User-scoped order history queries using immutable order-line snapshots."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from inventory_order.models import (
    Order,
    OrderItem,
    OrderReturnReceipt,
    OrderReturnReceiptItem,
    OrderReturnRequest,
    Product,
    User,
)
from inventory_order.models.base import utc_now_naive
from inventory_order.services.catalog import MAX_STORED_INTEGER
from inventory_order.services.stock_history import record_stock_movement
from inventory_order.services.order_status_history import (
    OrderStatusHistoryEntry,
    list_order_status_events,
    record_order_status_event,
)
from inventory_order.services.notifications import notify_user_order_status


@dataclass(frozen=True, slots=True)
class OrderHistoryItem:
    sku: str
    name: str
    unit_price_centavos: int
    quantity: int
    line_total_centavos: int


@dataclass(frozen=True, slots=True)
class OrderHistoryEntry:
    order_id: int
    order_number: str
    status: str
    total_centavos: int
    created_at: datetime
    items: tuple[OrderHistoryItem, ...]
    status_history: tuple[OrderStatusHistoryEntry, ...]


@dataclass(frozen=True, slots=True)
class AdminOrderEntry:
    """Admin-only projection with customer identity and immutable item snapshots."""

    order_id: int
    order_number: str
    customer_username: str
    customer_email: str | None
    status: str
    is_cancelled: bool
    total_centavos: int
    created_at: datetime
    updated_at: datetime
    items: tuple[OrderHistoryItem, ...]
    cancelled_by_username_snapshot: str | None
    cancelled_by_role: str | None
    cancelled_at: datetime | None
    status_history: tuple[OrderStatusHistoryEntry, ...]


class OrderNotFoundError(LookupError):
    """Raised when an Admin references an order that no longer exists."""


class InvalidOrderStatusError(ValueError):
    """Raised when an order status is outside the supported workflow."""


class OrderNotCancellableError(ValueError):
    """Raised when an order is not pending or was already cancelled."""


class OrderCancellationError(ValueError):
    """Raised when the full cancellation and stock return cannot be completed."""


ORDER_STATUSES = frozenset({"pending", "processing", "completed"})
ADMIN_ORDER_STATUSES = frozenset({"processing"})


async def list_user_orders(
    session: AsyncSession,
    *,
    user_id: int,
) -> list[OrderHistoryEntry]:
    """Load a user's own order history; callers must provide a DB-authenticated ID."""
    result = await session.scalars(
        select(Order)
        .where(Order.user_id == user_id)
        .order_by(Order.created_at.desc(), Order.id.desc())
    )
    orders = list(result.all())
    if not orders:
        return []

    order_ids = [order.id for order in orders]
    item_result = await session.scalars(
        select(OrderItem)
        .where(OrderItem.order_id.in_(order_ids))
        .order_by(OrderItem.order_id, OrderItem.id)
    )
    items_by_order: dict[int, list[OrderHistoryItem]] = {
        order_id: [] for order_id in order_ids
    }
    for item in item_result.all():
        items_by_order[item.order_id].append(
            OrderHistoryItem(
                sku=item.sku_snapshot,
                name=item.name_snapshot,
                unit_price_centavos=item.unit_price_centavos,
                quantity=item.quantity,
                line_total_centavos=item.line_total_centavos,
            )
        )
    status_history_by_order = await list_order_status_events(
        session,
        order_ids=order_ids,
    )

    return [
        OrderHistoryEntry(
            order_id=order.id,
            order_number=order.order_number,
            status=(
                "rejected"
                if order.is_cancelled and order.cancelled_by_role == "admin"
                else "cancelled"
                if order.is_cancelled
                else order.status
            ),
            total_centavos=order.total_centavos,
            created_at=order.created_at,
            items=tuple(items_by_order[order.id]),
            status_history=status_history_by_order.get(order.id, ()),
        )
        for order in orders
    ]


async def _build_admin_order_entries(
    session: AsyncSession,
    order_customers: list[tuple[Order, User]],
) -> list[AdminOrderEntry]:
    """Load line snapshots and status history for a bounded set of orders."""
    if not order_customers:
        return []

    order_ids = [order.id for order, _customer in order_customers]
    item_result = await session.scalars(
        select(OrderItem)
        .where(OrderItem.order_id.in_(order_ids))
        .order_by(OrderItem.order_id, OrderItem.id)
    )
    items_by_order: dict[int, list[OrderHistoryItem]] = {
        order_id: [] for order_id in order_ids
    }
    for item in item_result.all():
        items_by_order[item.order_id].append(
            OrderHistoryItem(
                sku=item.sku_snapshot,
                name=item.name_snapshot,
                unit_price_centavos=item.unit_price_centavos,
                quantity=item.quantity,
                line_total_centavos=item.line_total_centavos,
            )
        )
    status_history_by_order = await list_order_status_events(
        session,
        order_ids=order_ids,
    )

    return [
        AdminOrderEntry(
            order_id=order.id,
            order_number=order.order_number,
            customer_username=customer.username,
            customer_email=customer.email,
            status="cancelled" if order.is_cancelled else order.status,
            is_cancelled=order.is_cancelled,
            total_centavos=order.total_centavos,
            created_at=order.created_at,
            updated_at=order.updated_at,
            items=tuple(items_by_order[order.id]),
            cancelled_by_username_snapshot=order.cancelled_by_username_snapshot,
            cancelled_by_role=order.cancelled_by_role,
            cancelled_at=order.cancelled_at,
            status_history=status_history_by_order.get(order.id, ()),
        )
        for order, customer in order_customers
    ]


async def list_admin_orders(session: AsyncSession) -> list[AdminOrderEntry]:
    """Load all orders for exports, newest first."""
    result = await session.execute(
        select(Order, User)
        .join(User, User.id == Order.user_id)
        .order_by(Order.created_at.desc(), Order.id.desc())
    )
    return await _build_admin_order_entries(session, list(result.all()))


def _admin_order_conditions(
    *,
    search_query: str,
    status_filter: str,
):
    """Build bounded list filters without loading every order into Python."""
    conditions = []
    if status_filter == "cancelled":
        conditions.extend(
            [
                Order.is_cancelled.is_(True),
                or_(
                    Order.cancelled_by_role.is_(None),
                    Order.cancelled_by_role != "admin",
                ),
            ]
        )
    elif status_filter == "rejected":
        conditions.extend(
            [
                Order.is_cancelled.is_(True),
                Order.cancelled_by_role == "admin",
            ]
        )
    elif status_filter == "returned":
        expected_units = (
            select(func.coalesce(func.sum(OrderItem.quantity), 0))
            .where(OrderItem.order_id == Order.id)
            .correlate(Order)
            .scalar_subquery()
        )
        received_units = (
            select(func.coalesce(func.sum(OrderReturnReceiptItem.quantity_received), 0))
            .select_from(OrderReturnReceiptItem)
            .join(
                OrderReturnReceipt,
                OrderReturnReceipt.id == OrderReturnReceiptItem.receipt_id,
            )
            .join(
                OrderReturnRequest,
                OrderReturnRequest.id == OrderReturnReceipt.request_id,
            )
            .where(
                OrderReturnRequest.order_id == Order.id,
                OrderReturnRequest.status == "approved",
            )
            .correlate(Order)
            .scalar_subquery()
        )
        approved_return_exists = (
            select(OrderReturnRequest.id)
            .where(
                OrderReturnRequest.order_id == Order.id,
                OrderReturnRequest.status == "approved",
            )
            .correlate(Order)
            .exists()
        )
        conditions.append(
            and_(
                Order.status == "completed",
                Order.is_cancelled.is_(False),
                approved_return_exists,
                expected_units > 0,
                received_units >= expected_units,
            )
        )
    elif status_filter in ORDER_STATUSES:
        conditions.extend(
            [Order.status == status_filter, Order.is_cancelled.is_(False)]
        )

    query = search_query.strip().casefold()
    if query:
        escaped_query = (
            query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        )
        pattern = f"%{escaped_query}%"
        customer_and_order_matches = or_(
            func.lower(Order.order_number).like(pattern, escape="\\"),
            func.lower(User.username).like(pattern, escape="\\"),
            func.lower(User.email).like(pattern, escape="\\"),
        )
        item_match = (
            select(OrderItem.id)
            .where(
                OrderItem.order_id == Order.id,
                or_(
                    func.lower(OrderItem.name_snapshot).like(pattern, escape="\\"),
                    func.lower(OrderItem.sku_snapshot).like(pattern, escape="\\"),
                ),
            )
            .exists()
        )
        conditions.append(or_(customer_and_order_matches, item_match))
    return conditions


async def count_admin_orders(
    session: AsyncSession,
    *,
    search_query: str = "",
    status_filter: str = "all",
) -> int:
    """Count filtered orders for the Admin pager without loading their rows."""
    conditions = _admin_order_conditions(
        search_query=search_query,
        status_filter=status_filter,
    )
    statement = (
        select(func.count(Order.id))
        .join(User, User.id == Order.user_id)
        .where(*conditions)
    )
    return int(await session.scalar(statement) or 0)


async def list_admin_orders_page(
    session: AsyncSession,
    *,
    page: int,
    page_size: int,
    search_query: str = "",
    status_filter: str = "all",
) -> list[AdminOrderEntry]:
    """Fetch one newest-first Admin order page and its item/status snapshots."""
    safe_page = max(1, page)
    safe_page_size = min(max(1, page_size), 100)
    conditions = _admin_order_conditions(
        search_query=search_query,
        status_filter=status_filter,
    )
    result = await session.execute(
        select(Order, User)
        .join(User, User.id == Order.user_id)
        .where(*conditions)
        .order_by(Order.created_at.desc(), Order.id.desc())
        .offset((safe_page - 1) * safe_page_size)
        .limit(safe_page_size)
    )
    return await _build_admin_order_entries(session, list(result.all()))


async def set_order_status(
    session: AsyncSession,
    *,
    order_id: int,
    status: str,
    actor_user_id: int,
    actor_username: str,
    actor_role: str,
) -> Order:
    """Set an Admin-managed status and record its actor without changing stock."""
    if isinstance(order_id, bool) or not isinstance(order_id, int) or order_id < 1:
        raise OrderNotFoundError("Order was not found.")
    if not isinstance(status, str):
        raise InvalidOrderStatusError("Admins can only accept pending orders.")
    normalized_status = status.strip().casefold()
    if normalized_status not in ADMIN_ORDER_STATUSES:
        raise InvalidOrderStatusError(
            "Admins can accept orders; users confirm when they receive them."
        )
    if (
        isinstance(actor_user_id, bool)
        or not isinstance(actor_user_id, int)
        or actor_user_id < 1
        or not isinstance(actor_username, str)
        or not actor_username.strip()
        or len(actor_username.strip()) > 64
        or actor_role != "admin"
    ):
        raise InvalidOrderStatusError("Only a valid Admin can update an order status.")

    order = await session.scalar(
        select(Order).where(Order.id == order_id).with_for_update()
    )
    if order is None:
        raise OrderNotFoundError("Order was not found.")
    if order.is_cancelled:
        raise InvalidOrderStatusError("A cancelled order cannot be changed.")
    if order.status == normalized_status:
        return order
    allowed_next_statuses = {"pending": {"processing"}}
    if normalized_status not in allowed_next_statuses.get(order.status, set()):
        raise InvalidOrderStatusError(
            "Only pending orders can be accepted by an Admin. Users confirm receipt."
        )

    changed_at = utc_now_naive()
    result = await session.execute(
        update(Order)
        .where(
            Order.id == order_id,
            Order.is_cancelled.is_(False),
            Order.status == order.status,
        )
        .values(status=normalized_status, updated_at=changed_at)
    )
    if result.rowcount != 1:
        latest_order = await session.get(Order, order_id, populate_existing=True)
        if latest_order is None:
            raise OrderNotFoundError("Order was not found.")
        if latest_order.is_cancelled:
            raise InvalidOrderStatusError("A cancelled order cannot be changed.")
        if latest_order.status == normalized_status:
            return latest_order
        raise InvalidOrderStatusError(
            "The order status changed during this update. Refresh and try again."
        )
    await record_order_status_event(
        session,
        order_id=order_id,
        status=normalized_status,
        actor_user_id=actor_user_id,
        actor_username=actor_username,
        actor_role=actor_role,
        changed_at=changed_at,
    )
    await notify_user_order_status(
        session,
        order=order,
        status=normalized_status,
    )
    order = await session.get(Order, order_id, populate_existing=True)
    if order is None:
        raise OrderNotFoundError("Order was not found.")
    await session.flush()
    return order


async def mark_order_received(
    session: AsyncSession,
    *,
    order_id: int,
    owner_user_id: int,
    actor_user_id: int,
    actor_username: str,
    actor_role: str,
) -> tuple[Order, bool]:
    """Complete an accepted order only when its owning User confirms receipt."""
    if isinstance(order_id, bool) or not isinstance(order_id, int) or order_id < 1:
        raise OrderNotFoundError("Order was not found.")
    if (
        isinstance(owner_user_id, bool)
        or not isinstance(owner_user_id, int)
        or owner_user_id < 1
        or isinstance(actor_user_id, bool)
        or not isinstance(actor_user_id, int)
        or actor_user_id != owner_user_id
        or not isinstance(actor_username, str)
        or not 1 <= len(actor_username.strip()) <= 64
        or actor_role != "user"
    ):
        raise InvalidOrderStatusError("Only the order's owner can confirm receipt.")

    order = await session.scalar(
        select(Order)
        .where(Order.id == order_id, Order.user_id == owner_user_id)
        .with_for_update()
    )
    if order is None:
        raise OrderNotFoundError("Order was not found.")
    if order.is_cancelled or order.status == "cancelled":
        raise InvalidOrderStatusError("A cancelled order cannot be marked received.")
    if order.status == "completed":
        return order, False
    if order.status != "processing":
        raise InvalidOrderStatusError(
            "The Admin must accept this order before you can confirm receipt."
        )

    changed_at = utc_now_naive()
    result = await session.execute(
        update(Order)
        .where(
            Order.id == order_id,
            Order.user_id == owner_user_id,
            Order.is_cancelled.is_(False),
            Order.status == "processing",
        )
        .values(status="completed", updated_at=changed_at)
    )
    if result.rowcount != 1:
        latest_order = await session.scalar(
            select(Order)
            .where(Order.id == order_id, Order.user_id == owner_user_id)
            .execution_options(populate_existing=True)
        )
        if latest_order is None:
            raise OrderNotFoundError("Order was not found.")
        if latest_order.status == "completed" and not latest_order.is_cancelled:
            return latest_order, False
        raise InvalidOrderStatusError(
            "The order status changed. Refresh your orders and try again."
        )

    await record_order_status_event(
        session,
        order_id=order_id,
        status="completed",
        actor_user_id=actor_user_id,
        actor_username=actor_username,
        actor_role=actor_role,
        changed_at=changed_at,
    )
    completed_order = await session.get(Order, order_id, populate_existing=True)
    if completed_order is None:
        raise OrderNotFoundError("Order was not found.")
    await session.flush()
    return completed_order, True


async def cancel_order(
    session: AsyncSession,
    *,
    order_id: int,
    actor_user_id: int,
    actor_username: str,
    actor_role: str,
    owner_user_id: int | None = None,
) -> Order:
    """Cancel a pending order and restore every item in the caller's transaction.

    User callers must pass their own ID as ``owner_user_id``. Admin callers omit
    it. The conditional first write serializes duplicate cancellation attempts;
    stock and audit rows are written only after this order has been claimed.
    """
    if isinstance(order_id, bool) or not isinstance(order_id, int) or order_id < 1:
        raise OrderNotFoundError("Order was not found.")
    if (
        isinstance(actor_user_id, bool)
        or not isinstance(actor_user_id, int)
        or actor_user_id < 1
        or not isinstance(actor_username, str)
        or not actor_username.strip()
        or len(actor_username.strip()) > 64
        or actor_role not in {"user", "admin"}
    ):
        raise OrderCancellationError("The account cancelling this order is invalid.")
    if (actor_role == "user" and owner_user_id != actor_user_id) or (
        actor_role == "admin" and owner_user_id is not None
    ):
        raise OrderCancellationError("The order cannot be cancelled by this account.")

    conditions = [
        Order.id == order_id,
        Order.status == "pending",
        Order.is_cancelled.is_(False),
    ]
    if owner_user_id is not None:
        conditions.append(Order.user_id == owner_user_id)

    cancelled_at = utc_now_naive()
    result = await session.execute(
        update(Order)
        .where(*conditions)
        .values(
            is_cancelled=True,
            cancelled_at=cancelled_at,
            cancelled_by_username_snapshot=actor_username.strip(),
            cancelled_by_role=actor_role,
            updated_at=cancelled_at,
        )
    )
    if result.rowcount != 1:
        lookup = select(Order).where(Order.id == order_id)
        if owner_user_id is not None:
            lookup = lookup.where(Order.user_id == owner_user_id)
        order = await session.scalar(lookup)
        if order is None:
            raise OrderNotFoundError("Order was not found.")
        if order.is_cancelled:
            raise OrderNotCancellableError("This order has already been cancelled.")
        raise OrderNotCancellableError(
            "Only pending orders can be cancelled. Processing or completed orders cannot be cancelled."
        )

    order = await session.get(Order, order_id, populate_existing=True)
    if order is None:
        raise OrderNotFoundError("Order was not found.")
    item_result = await session.scalars(
        select(OrderItem)
        .where(OrderItem.order_id == order_id)
        .order_by(OrderItem.product_id, OrderItem.id)
    )
    items = list(item_result.all())
    if not items:
        raise OrderCancellationError(
            "This order has no saved items, so its stock could not be restored."
        )

    for item in items:
        product = await session.scalar(
            select(Product)
            .where(Product.id == item.product_id)
            .with_for_update()
        )
        if product is None:
            raise OrderCancellationError(
                "A product from this order could not be found. No cancellation changes were saved."
            )
        stock_before = product.stock
        if stock_before > MAX_STORED_INTEGER - item.quantity:
            raise OrderCancellationError(
                "Stock could not be restored safely. No cancellation changes were saved."
            )
        stock_after = stock_before + item.quantity
        product.stock = stock_after
        await record_stock_movement(
            session,
            product=product,
            stock_before=stock_before,
            stock_after=stock_after,
            reason=(
                f"Rejected order {order.order_number}; returned to stock"
                if actor_role == "admin"
                else f"Cancelled order {order.order_number}; returned to stock"
            ),
            movement_type="adjustment",
            actor_user_id=actor_user_id,
            actor_username=actor_username.strip(),
            order_id=order.id,
            order_number=order.order_number,
        )

    await record_order_status_event(
        session,
        order_id=order.id,
        status="cancelled",
        actor_user_id=actor_user_id,
        actor_username=actor_username,
        actor_role=actor_role,
        changed_at=cancelled_at,
    )
    await notify_user_order_status(
        session,
        order=order,
        status="rejected" if actor_role == "admin" else "cancelled",
    )
    await session.flush()
    return order
