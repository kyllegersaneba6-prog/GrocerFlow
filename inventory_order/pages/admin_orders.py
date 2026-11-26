"""Responsive Admin order list with customer, snapshot details and status actions."""

from __future__ import annotations

import reflex as rx

from inventory_order.components.layout import app_header, loading_shell
from inventory_order.state.admin_orders import AdminOrderView, AdminOrdersState
from inventory_order.state.auth import AuthState


def _admin_order_card(order: AdminOrderView) -> rx.Component:
    return rx.card(
        rx.vstack(
            rx.hstack(
                rx.vstack(
                    rx.heading(order.order_number, size="4"),
                    rx.text("Placed ", order.created_at_display, color="gray", size="2"),
                    rx.cond(
                        order.cancelled_by_display != "",
                        rx.text("Cancelled by ", order.cancelled_by_display, color="gray", size="2"),
                        rx.fragment(),
                    ),
                    align="start",
                    spacing="1",
                ),
                rx.spacer(),
                rx.badge(
                    order.status.title(),
                    color_scheme=rx.cond(
                        order.status == "cancelled",
                        "red",
                        rx.cond(order.status == "completed", "green", "blue"),
                    ),
                    variant="soft",
                ),
                width="100%",
                wrap="wrap",
                align="center",
            ),
            rx.separator(),
            rx.grid(
                rx.vstack(
                    rx.text("Customer", weight="bold"),
                    rx.text(order.customer_username),
                    rx.cond(
                        order.customer_email != "",
                        rx.text(order.customer_email, color="gray", size="2"),
                        rx.fragment(),
                    ),
                    align="start",
                    spacing="1",
                ),
                rx.vstack(
                    rx.text("Order total", weight="bold"),
                    rx.heading(order.total_display, size="5"),
                    align="start",
                    spacing="1",
                ),
                columns={"initial": "1", "sm": "2"},
                width="100%",
                spacing="4",
            ),
            rx.vstack(
                rx.text("Items (price snapshots)", weight="bold"),
                rx.text(
                    order.items_summary,
                    white_space="pre-wrap",
                    width="100%",
                ),
                align="start",
                spacing="2",
                width="100%",
            ),
            rx.separator(),
            rx.grid(
                rx.text("Last updated: ", order.updated_at_display, color="gray", size="2"),
                rx.vstack(
                    rx.text("Update status", weight="medium"),
                    rx.cond(
                        order.status == "cancelled",
                        rx.badge(
                            "Cancelled — stock returned",
                            color_scheme="red",
                            variant="soft",
                        ),
                        rx.select(
                            ["Pending", "Processing", "Completed"],
                            value=rx.cond(
                                order.status == "pending",
                                "Pending",
                                rx.cond(
                                    order.status == "processing",
                                    "Processing",
                                    "Completed",
                                ),
                            ),
                            on_change=lambda status: AdminOrdersState.change_order_status(
                                order.order_id,
                                status,
                            ),
                            disabled=AdminOrdersState.order_action_pending,
                            aria_label=f"Status for {order.order_number}",
                            width="100%",
                        ),
                    ),
                    rx.cond(
                        order.status == "pending",
                        rx.alert_dialog.root(
                            rx.alert_dialog.trigger(
                                rx.button(
                                    "Cancel order",
                                    variant="soft",
                                    color_scheme="red",
                                    disabled=AdminOrdersState.order_action_pending,
                                )
                            ),
                            rx.alert_dialog.content(
                                rx.alert_dialog.title("Cancel this pending order?"),
                                rx.alert_dialog.description(
                                    "All saved item quantities will be returned to inventory in the same transaction. This cannot be undone."
                                ),
                                rx.hstack(
                                    rx.alert_dialog.cancel(
                                        rx.button("Keep order", variant="soft")
                                    ),
                                    rx.alert_dialog.action(
                                        rx.button(
                                            "Confirm cancellation",
                                            on_click=AdminOrdersState.cancel_pending_order(
                                                order.order_id
                                            ),
                                            color_scheme="red",
                                            disabled=AdminOrdersState.order_action_pending,
                                        )
                                    ),
                                    justify="end",
                                    spacing="3",
                                ),
                                max_width="30rem",
                            ),
                        ),
                        rx.fragment(),
                    ),
                    align="start",
                    spacing="1",
                ),
                columns={"initial": "1", "sm": "2"},
                width="100%",
                spacing="4",
                align="center",
            ),
            align="start",
            spacing="4",
            width="100%",
        ),
        width="100%",
    )


def admin_orders_page() -> rx.Component:
    private_page = rx.vstack(
        rx.toast.provider(),
        app_header(role="admin", active="orders", logout_handler=AdminOrdersState.logout),
        rx.vstack(
        rx.hstack(
            rx.vstack(
                rx.heading("Orders", size="7"),
                rx.text(
                    "Review customer orders and update their processing status.",
                    color="gray",
                ),
                rx.text("New checkouts and stock changes appear automatically.", color="gray", size="2"),
                align="start",
                spacing="2",
            ),
            rx.spacer(),
            rx.button(
                rx.cond(AdminOrdersState.is_exporting, "Preparing CSV…", "Export CSV"),
                on_click=AdminOrdersState.export_orders_csv,
                variant="soft",
                disabled=(
                    AdminOrdersState.is_exporting
                    | AdminOrdersState.is_loading_orders
                    | AdminOrdersState.order_action_pending
                ),
            ),
            rx.button(
                rx.cond(AdminOrdersState.is_loading_orders, "Refreshing…", "Refresh now"),
                on_click=AdminOrdersState.refresh_orders,
                variant="soft",
                disabled=AdminOrdersState.is_loading_orders | AdminOrdersState.order_action_pending,
            ),
            width="100%",
            wrap="wrap",
            align="center",
        ),
        rx.cond(
            AdminOrdersState.orders_error != "",
            rx.text(AdminOrdersState.orders_error, color="red", role="alert"),
            rx.fragment(),
        ),
        rx.cond(
            AdminOrdersState.is_loading_orders,
            rx.center(rx.spinner(), min_height="15rem", width="100%"),
            rx.cond(
                AdminOrdersState.order_projection.error != "",
                rx.center(
                    rx.vstack(
                        rx.text(AdminOrdersState.order_projection.error, color="red"),
                        rx.button(
                            "Retry",
                            on_click=AdminOrdersState.refresh_orders,
                            disabled=AdminOrdersState.is_loading_orders,
                        ),
                        align="center",
                    ),
                    min_height="15rem",
                    width="100%",
                ),
                rx.cond(
                    AdminOrdersState.order_projection.orders.length() == 0,
                    rx.center(
                        rx.vstack(
                            rx.heading("No orders yet", size="4"),
                            rx.text(
                                "Orders appear here after Users complete checkout.",
                                color="gray",
                            ),
                            align="center",
                            spacing="3",
                        ),
                        min_height="18rem",
                        width="100%",
                    ),
                    rx.vstack(
                        rx.foreach(
                            AdminOrdersState.order_projection.orders,
                            _admin_order_card,
                        ),
                        width="100%",
                        max_width="68rem",
                        align="stretch",
                        spacing="4",
                    ),
                ),
            ),
        ),
            width="100%",
            max_width="76rem",
            margin_x="auto",
            align="start",
            padding={"initial": "1rem", "md": "2rem"},
            spacing="5",
        ),
        width="100%",
        min_height="100vh",
        align="start",
        spacing="0",
    )
    return rx.cond(
        AuthState.auth_status == "checking",
        loading_shell("Checking Admin access…"),
        rx.cond(
            AuthState.auth_status == "admin",
            rx.cond(
                AdminOrdersState.orders_ready,
                private_page,
                loading_shell("Connecting to Admin updates…"),
            ),
            rx.center(rx.text("Access denied. Redirecting…"), min_height="100vh"),
        ),
    )
