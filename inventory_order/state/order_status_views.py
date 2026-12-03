"""Presentation-safe order status timeline rows shared by User and Admin views."""

from __future__ import annotations

from dataclasses import dataclass

from inventory_order.services.order_status_history import OrderStatusHistoryEntry


@dataclass(frozen=True, slots=True)
class OrderStatusHistoryView:
    status_label: str
    changed_at_display: str
    changed_by_display: str


def to_status_history_views(
    entries: tuple[OrderStatusHistoryEntry, ...],
) -> list[OrderStatusHistoryView]:
    """Format stored UTC timestamps and make migration-era attribution limits clear."""
    views: list[OrderStatusHistoryView] = []
    for entry in entries:
        changed_by = (
            "Existing order record · earlier updater unavailable"
            if entry.actor_role == "system"
            else f"{entry.actor_username} ({entry.actor_role.title()})"
        )
        status_label = (
            "Accepted"
            if entry.status == "processing" and entry.actor_role == "admin"
            else "Rejected"
            if entry.status == "cancelled" and entry.actor_role == "admin"
            else entry.status.title()
        )
        views.append(
            OrderStatusHistoryView(
                status_label=status_label,
                changed_at_display=entry.changed_at.strftime(
                    "%b %d, %Y %I:%M:%S %p UTC"
                ),
                changed_by_display=changed_by,
            )
        )
    return views
