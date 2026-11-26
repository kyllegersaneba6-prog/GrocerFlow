"""Responsive User order history page."""

from __future__ import annotations

import reflex as rx

from inventory_order.components.layout import app_header, loading_shell
from inventory_order.state.auth import AuthState
from inventory_order.state.orders import OrderHistoryView, UserOrdersState


def _order_card(order: OrderHistoryView) -> rx.Component:
    return rx.card(
        rx.vstack(
            rx.heading(
                "GrocerFlow · Order Receipt",
                size="4",
                class_name="receipt-print-title",
            ),
            rx.hstack(
                rx.vstack(
                    rx.heading(order.order_number, size="4"),
                    rx.text(order.created_at_display, color="gray", size="2"),
                    rx.text(
                        "Customer: ",
                        UserOrdersState.orders_owner_username,
                        size="2",
                    ),
                    align="start",
                    spacing="1",
                ),
                rx.spacer(),
                rx.badge(
                    rx.cond(
                        order.status == "cancelled",
                        "Cancelled",
                        rx.cond(
                            order.status == "pending",
                            "Pending",
                            rx.cond(
                                order.status == "processing",
                                "Processing",
                                "Completed",
                            ),
                        ),
                    ),
                    color_scheme=rx.cond(
                        order.status == "cancelled",
                        "red",
                        rx.cond(
                            order.status == "completed",
                            "green",
                            rx.cond(order.status == "pending", "orange", "blue"),
                        ),
                    ),
                    variant="soft",
                ),
                width="100%",
                wrap="wrap",
                align="center",
            ),
            rx.separator(),
            rx.cond(
                order.status == "cancelled",
                rx.text(
                    "This order was cancelled and its items were returned to inventory.",
                    color="red",
                    size="2",
                ),
                rx.fragment(),
            ),
            rx.text(
                order.items_summary,
                width="100%",
                white_space="pre-wrap",
            ),
            rx.separator(),
            rx.hstack(
                rx.text("Order total", weight="bold"),
                rx.spacer(),
                rx.heading(order.total_display, size="5"),
                width="100%",
            ),
            rx.text(
                "Order confirmation only — no payment was processed.",
                size="1",
                color="gray",
                class_name="receipt-payment-note",
            ),
            rx.hstack(
                rx.button(
                    "Print receipt",
                    on_click=UserOrdersState.print_receipt(order.order_id),
                    variant="soft",
                    class_name="receipt-print-button",
                ),
                rx.cond(
                    order.status == "pending",
                    rx.alert_dialog.root(
                        rx.alert_dialog.trigger(
                            rx.button(
                                "Cancel order",
                                variant="soft",
                                color_scheme="red",
                                disabled=UserOrdersState.order_action_pending,
                            )
                        ),
                        rx.alert_dialog.content(
                            rx.alert_dialog.title("Cancel this order?"),
                            rx.alert_dialog.description(
                                "The order must still be Pending. Cancelling returns its items to inventory and cannot be undone."
                            ),
                            rx.hstack(
                                rx.alert_dialog.cancel(
                                    rx.button("Keep order", variant="soft")
                                ),
                                rx.alert_dialog.action(
                                    rx.button(
                                        "Confirm cancellation",
                                        on_click=UserOrdersState.cancel_pending_order(
                                            order.order_id
                                        ),
                                        color_scheme="red",
                                        disabled=UserOrdersState.order_action_pending,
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
                width="100%",
                wrap="wrap",
                spacing="2",
                class_name="user-order-actions",
            ),
            width="100%",
            align="start",
            spacing="3",
        ),
        width="100%",
        class_name=rx.cond(
            UserOrdersState.print_order_id == order.order_id,
            "order-receipt-card print-target",
            "order-receipt-card",
        ),
    )


def order_history_page() -> rx.Component:
    private_page = rx.vstack(
        rx.toast.provider(),
        app_header(role="user", active="orders", logout_handler=UserOrdersState.logout),
        rx.vstack(
            rx.vstack(
                rx.heading("My orders", size="7", class_name="user-page-title"),
                rx.text("Order history for your account, including saved item prices.", color="gray"),
                align="center",
                spacing="1",
                width="100%",
                text_align="center",
            ),
            rx.cond(
                UserOrdersState.orders_error != "",
                rx.text(UserOrdersState.orders_error, color="red", role="alert", width="100%"),
                rx.fragment(),
            ),
            rx.cond(
                UserOrdersState.is_loading_orders,
                rx.center(rx.spinner(), min_height="15rem", width="100%"),
                rx.cond(
                    UserOrdersState.orders == [],
                    rx.center(
                        rx.vstack(
                            rx.heading("No orders yet", size="4"),
                            rx.text("Orders you place will appear here.", color="gray"),
                            rx.link(rx.button("Browse products"), href="/user"),
                            align="center",
                            spacing="3",
                        ),
                        min_height="18rem",
                        width="100%",
                    ),
                    rx.vstack(
                        rx.foreach(UserOrdersState.orders, _order_card),
                        width="100%",
                        align="stretch",
                        spacing="4",
                    ),
                ),
            ),
            width="100%",
            max_width="58rem",
            margin_x="auto",
            align="stretch",
            padding={"initial": "1rem", "md": "2rem"},
            spacing="5",
        ),
        width="100%",
        min_height="100vh",
        align="start",
        spacing="0",
        class_name="app-page",
    )
    return rx.cond(
        AuthState.auth_status == "checking",
        loading_shell("Checking your account…"),
        rx.cond(
            AuthState.auth_status == "user",
            rx.cond(
                UserOrdersState.orders_owner_username == AuthState.username,
                private_page,
                rx.center(
                    rx.vstack(
                        rx.spinner(),
                        rx.text("Loading your order history…"),
                        align="center",
                    ),
                    min_height="100vh",
                ),
            ),
            rx.center(rx.text("Access denied. Redirecting…"), min_height="100vh"),
        ),
    )
