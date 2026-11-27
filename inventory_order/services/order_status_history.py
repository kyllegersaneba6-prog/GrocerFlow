"""Atomic status-history writes and batched timeline queries."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from inventory_order.models import OrderStatusEvent
from inventory_order.models.base import utc_now_naive


ORDER_STATUS_HISTORY_STATUSES = frozenset(
    {"pending", "processing", "completed", "cancelled"}
)
STATUS_EVENT_ACTOR_ROLES = frozenset({"admin", "user", "system"})


@dataclass(frozen=True, slots=True)
class OrderStatusHistoryEntry:
    """Status event data returned to already-authorized order projections."""

    status: str
    actor_username: str
    actor_role: str
    changed_at: datetime


class InvalidOrderStatusEventError(ValueError):
    """Raised when status-history data is malformed."""


async def record_order_status_event(
    session: AsyncSession,
    *,
    order_id: int,
    status: str,
    actor_user_id: int | None,
    actor_username: str,
    actor_role: str,
    changed_at: datetime | None = None,
) -> OrderStatusEvent:
    """Stage an immutable status event in the caller's transaction."""
    if isinstance(order_id, bool) or not isinstance(order_id, int) or order_id < 1:
        raise InvalidOrderStatusEventError("The order status event has an invalid order.")
    if not isinstance(status, str) or status.strip().casefold() not in ORDER_STATUS_HISTORY_STATUSES:
        raise InvalidOrderStatusEventError("The order status event is not supported.")
    if not isinstance(actor_username, str) or not 1 <= len(actor_username.strip()) <= 64:
        raise InvalidOrderStatusEventError("The order status event actor is invalid.")
    if not isinstance(actor_role, str) or actor_role not in STATUS_EVENT_ACTOR_ROLES:
        raise InvalidOrderStatusEventError("The order status event role is invalid.")
    if actor_role == "system":
        if actor_user_id is not None:
            raise InvalidOrderStatusEventError("A historical system event cannot name an account ID.")
    elif (
        isinstance(actor_user_id, bool)
        or not isinstance(actor_user_id, int)
        or actor_user_id < 1
    ):
        raise InvalidOrderStatusEventError("A User or Admin status event needs an account ID.")
    if changed_at is not None and not isinstance(changed_at, datetime):
        raise InvalidOrderStatusEventError("The order status event time is invalid.")

    event = OrderStatusEvent(
        order_id=order_id,
        status=status.strip().casefold(),
        actor_user_id=actor_user_id,
        actor_username_snapshot=actor_username.strip(),
        actor_role=actor_role,
    )
    if changed_at is not None:
        event.changed_at = changed_at
    else:
        event.changed_at = utc_now_naive()
    session.add(event)
    await session.flush()
    return event


async def list_order_status_events(
    session: AsyncSession,
    *,
    order_ids: list[int],
) -> dict[int, tuple[OrderStatusHistoryEntry, ...]]:
    """Batch-load chronological event histories for the supplied order IDs."""
    if not order_ids:
        return {}
    result = await session.scalars(
        select(OrderStatusEvent)
        .where(OrderStatusEvent.order_id.in_(order_ids))
        .order_by(
            OrderStatusEvent.order_id,
            OrderStatusEvent.changed_at,
            OrderStatusEvent.id,
        )
    )
    entries_by_order: dict[int, list[OrderStatusHistoryEntry]] = {
        order_id: [] for order_id in order_ids
    }
    for event in result.all():
        entries_by_order[event.order_id].append(
            OrderStatusHistoryEntry(
                status=event.status,
                actor_username=event.actor_username_snapshot,
                actor_role=event.actor_role,
                changed_at=event.changed_at,
            )
        )
    return {order_id: tuple(entries) for order_id, entries in entries_by_order.items()}
