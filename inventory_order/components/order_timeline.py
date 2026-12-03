"""Shared compact timeline for persisted order status events."""

from __future__ import annotations

import reflex as rx

from inventory_order.state.order_status_views import OrderStatusHistoryView


def _status_event_row(event: OrderStatusHistoryView) -> rx.Component:
    return rx.hstack(
        rx.badge(
            event.status_label,
            color_scheme=rx.cond(
                event.status_label == "Completed",
                "green",
                rx.cond(
                    (event.status_label == "Cancelled")
                    | (event.status_label == "Rejected"),
                    "red",
                    rx.cond(event.status_label == "Pending", "orange", "blue"),
                ),
            ),
            variant="soft",
        ),
        rx.vstack(
            rx.text(event.changed_at_display, size="2"),
            rx.text("Updated by ", event.changed_by_display, color="gray", size="1"),
            align="start",
            spacing="1",
        ),
        width="100%",
        align="start",
        spacing="3",
        class_name="order-status-event",
    )


def order_status_timeline(
    events: list[OrderStatusHistoryView],
) -> rx.Component:
    """Render chronological status, time, and actor rows for an order."""
    return rx.vstack(
        rx.text("Status history", weight="bold"),
        rx.foreach(events, _status_event_row),
        width="100%",
        align="start",
        spacing="2",
        class_name="order-status-history",
    )
