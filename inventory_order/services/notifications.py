"""Persistent notification writes and recipient-scoped notification queries."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from inventory_order.models import Notification, Order, Product, User
from inventory_order.models.base import utc_now_naive
from inventory_order.services.authentication import (
    AuthenticationRequired,
    Principal,
    resolve_session,
)


async def notify_admins_new_order(
    session: AsyncSession,
    *,
    order: Order,
    customer_username: str,
) -> int:
    """Create one Admin notification per active Admin in the caller's transaction."""
    admin_ids = list(
        (
            await session.scalars(
                select(User.id).where(
                    User.role == "admin",
                    User.is_active.is_(True),
                )
            )
        ).all()
    )
    session.add_all(
        [
            Notification(
                recipient_user_id=admin_id,
                kind="admin_new_order",
                title="New order received",
                message=f"Order {order.order_number} was placed by {customer_username}.",
                order_id=order.id,
            )
            for admin_id in admin_ids
        ]
    )
    return len(admin_ids)


async def notify_user_order_status(
    session: AsyncSession,
    *,
    order: Order,
    status: str,
) -> None:
    """Record an order status update for the customer who owns that order."""
    readable_status = {
        "processing": "Accepted",
        "rejected": "Rejected",
    }.get(status, status.replace("_", " ").title())
    session.add(
        Notification(
            recipient_user_id=order.user_id,
            kind="user_order_status",
            title="Order status updated",
            message=f"Order {order.order_number} is now {readable_status}.",
            order_id=order.id,
        )
    )


async def notify_admins_low_stock_transition(
    session: AsyncSession,
    *,
    product: Product,
    previous_stock: int | None,
    previous_threshold: int | None,
    previous_active: bool | None = True,
) -> int:
    """Notify Admins only when an active product enters its low-stock range."""
    if not product.is_active or product.stock > product.low_stock_threshold:
        return 0
    was_low = (
        previous_active is not False
        and previous_stock is not None
        and previous_threshold is not None
        and previous_stock <= previous_threshold
    )
    if was_low:
        return 0

    admin_ids = list(
        (
            await session.scalars(
                select(User.id).where(
                    User.role == "admin",
                    User.is_active.is_(True),
                )
            )
        ).all()
    )
    title = "Out of stock" if product.stock == 0 else "Low stock alert"
    message = (
        f"{product.sku} — {product.name} has {product.stock} unit(s) remaining."
    )
    session.add_all(
        [
            Notification(
                recipient_user_id=admin_id,
                kind="admin_low_stock",
                title=title,
                message=message,
                product_id=product.id,
            )
            for admin_id in admin_ids
        ]
    )
    return len(admin_ids)


async def list_current_notifications(
    session: AsyncSession,
    *,
    client_token: str,
    limit: int = 20,
) -> tuple[Principal, list[Notification]]:
    """Load recent notification rows for the account authenticated by this token."""
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 50:
        raise ValueError("Notification page size is invalid.")
    principal = await resolve_session(session, client_token=client_token)
    if principal is None:
        raise AuthenticationRequired("Sign in to view notifications.")
    rows = await session.scalars(
        select(Notification)
        .where(Notification.recipient_user_id == principal.user_id)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(limit)
    )
    return principal, list(rows.all())


async def mark_current_notification_read(
    session: AsyncSession,
    *,
    client_token: str,
    notification_id: int,
) -> bool:
    """Mark a notification read only if it belongs to the signed-in recipient."""
    if (
        isinstance(notification_id, bool)
        or not isinstance(notification_id, int)
        or notification_id < 1
    ):
        return False
    principal = await resolve_session(session, client_token=client_token)
    if principal is None:
        raise AuthenticationRequired("Sign in to update notifications.")
    notification = await session.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.recipient_user_id == principal.user_id,
        )
    )
    if notification is None:
        return False
    if notification.read_at is None:
        notification.read_at = utc_now_naive()
        await session.flush()
    return True
