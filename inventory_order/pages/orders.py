"""Responsive User order history page."""

from __future__ import annotations

import reflex as rx

from inventory_order.components.layout import (
    app_header,
    app_toast_provider,
    loading_shell,
    user_nav_button,
)
from inventory_order.components.order_timeline import order_status_timeline
from inventory_order.pages.shop import user_cart_dialog
from inventory_order.state.auth import AuthState
from inventory_order.state.orders import OrderHistoryView, UserOrdersState


def _order_details(order: OrderHistoryView) -> rx.Component:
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
                        order.status == "rejected",
                        "Rejected",
                        rx.cond(
                            order.status == "cancelled",
                            "Cancelled",
                            rx.cond(
                                order.status == "pending",
                                "Pending",
                                rx.cond(
                                    order.status == "processing",
                                    "Accepted",
                                    "Completed",
                                ),
                            ),
                        ),
                    ),
                    color_scheme=rx.cond(
                        (order.status == "cancelled") | (order.status == "rejected"),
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
                order.status == "rejected",
                rx.text(
                    "The Admin rejected this order. Its reserved items were returned to inventory.",
                    color="red",
                    size="2",
                ),
                rx.cond(
                    order.status == "cancelled",
                    rx.text(
                        "This order was cancelled and its items were returned to inventory.",
                        color="red",
                        size="2",
                    ),
                    rx.cond(
                        order.status == "processing",
                        rx.text("The Admin accepted this order and it is being processed.", color="blue", size="2"),
                        rx.cond(
                            order.status == "completed",
                            rx.text(
                                "You confirmed receipt of this order.",
                                color="green",
                                size="2",
                            ),
                            rx.fragment(),
                        ),
                    ),
                ),
            ),
            rx.text(
                order.items_summary,
                width="100%",
                white_space="pre-wrap",
            ),
            rx.cond(
                order.status_history.length() > 0,
                order_status_timeline(order.status_history),
                rx.fragment(),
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
            rx.cond(
                order.return_request_status != "",
                rx.vstack(
                    rx.separator(),
                    rx.hstack(
                        rx.text("Return/refund request", weight="bold"),
                        rx.spacer(),
                        rx.badge(
                            rx.cond(
                                order.return_request_status == "pending",
                                "Pending review",
                                rx.cond(
                                    order.return_request_status == "approved",
                                    "Approved",
                                    "Rejected",
                                ),
                            ),
                            color_scheme=rx.cond(
                                order.return_request_status == "approved",
                                "green",
                                rx.cond(
                                    order.return_request_status == "rejected",
                                    "red",
                                    "orange",
                                ),
                            ),
                            variant="soft",
                        ),
                    ),
                    rx.text(
                        "Reason: ",
                        order.return_request_reason,
                        size="2",
                        white_space="pre-wrap",
                    ),
                    rx.cond(
                        order.return_request_admin_note != "",
                        rx.text(
                            "Admin note: ",
                            order.return_request_admin_note,
                            color="gray",
                            size="2",
                            white_space="pre-wrap",
                        ),
                        rx.fragment(),
                    ),
                    rx.text(
                        "Requested ",
                        order.return_request_requested_at,
                        color="gray",
                        size="1",
                    ),
                    rx.cond(
                        order.return_request_reviewed_by != "",
                        rx.text(
                            "Reviewed by ",
                            order.return_request_reviewed_by,
                            color="gray",
                            size="1",
                        ),
                        rx.fragment(),
                    ),
                    rx.text(
                        "This is a request record only; no payment or inventory change is processed.",
                        color="gray",
                        size="1",
                    ),
                    width="100%",
                    align="start",
                    spacing="2",
                ),
                rx.fragment(),
            ),
            rx.hstack(
                rx.button(
                    "Print receipt",
                    on_click=UserOrdersState.print_receipt(order.order_id),
                    variant="soft",
                    class_name="receipt-print-button",
                ),
                rx.cond(
                    order.status == "processing",
                    rx.button(
                        "Order received",
                        on_click=UserOrdersState.confirm_order_received(
                            order.order_id
                        ),
                        color_scheme="green",
                        disabled=UserOrdersState.order_action_pending,
                    ),
                    rx.fragment(),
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
                            class_name="app-dialog-content",
                        ),
                    ),
                    rx.fragment(),
                ),
                rx.cond(
                    (order.status == "completed")
                    & (order.return_request_status == ""),
                    rx.button(
                        "Request return/refund",
                        on_click=UserOrdersState.open_return_request_form(
                            order.order_id
                        ),
                        variant="soft",
                        disabled=UserOrdersState.return_action_pending,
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


def _order_row(order: OrderHistoryView) -> rx.Component:
    """Keep the order list scannable; show the full receipt on demand."""
    return rx.card(
        rx.hstack(
            rx.vstack(
                rx.text(order.order_number, weight="bold", size="2"),
                rx.text(order.created_at_display, color="gray", size="2"),
                align="start",
                spacing="1",
                min_width="0",
                flex="1",
            ),
            rx.cond(
                order.return_request_status != "",
                rx.badge(
                    rx.cond(
                        order.return_request_status == "pending",
                        "Return pending",
                        rx.cond(
                            order.return_request_status == "approved",
                            "Return approved",
                            "Return rejected",
                        ),
                    ),
                    color_scheme=rx.cond(
                        order.return_request_status == "approved",
                        "green",
                        rx.cond(
                            order.return_request_status == "rejected",
                            "red",
                            "orange",
                        ),
                    ),
                    variant="soft",
                ),
                rx.fragment(),
            ),
            rx.badge(
                rx.cond(
                    order.status == "rejected",
                    "Rejected",
                    rx.cond(
                        order.status == "cancelled",
                        "Cancelled",
                        rx.cond(
                            order.status == "pending",
                            "Pending",
                            rx.cond(
                                order.status == "processing",
                                "Accepted",
                                "Completed",
                            ),
                        ),
                    ),
                ),
                color_scheme=rx.cond(
                    (order.status == "cancelled") | (order.status == "rejected"),
                    "red",
                    rx.cond(
                        order.status == "completed",
                        "green",
                        rx.cond(order.status == "pending", "orange", "blue"),
                    ),
                ),
                variant="soft",
            ),
            rx.text(order.total_display, weight="bold", white_space="nowrap"),
            rx.button(
                "View",
                on_click=UserOrdersState.open_order_details(order.order_id),
                variant="soft",
                size="2",
                aria_label=f"View order {order.order_number}",
            ),
            align="center",
            width="100%",
            wrap="wrap",
            spacing="3",
        ),
        width="100%",
        class_name="user-order-row",
    )


def _selected_order_detail(order: OrderHistoryView) -> rx.Component:
    return rx.cond(
        UserOrdersState.selected_order_id == order.order_id,
        _order_details(order),
        rx.fragment(),
    )


def _return_request_form() -> rx.Component:
    return rx.card(
        rx.vstack(
            rx.heading("Request return/refund", size="4"),
            rx.text(
                "Order ",
                UserOrdersState.return_request_order_number,
                " · Requests are available for completed orders only.",
                color="gray",
                size="2",
            ),
            rx.text_area(
                value=UserOrdersState.return_request_reason,
                on_change=UserOrdersState.set_return_request_reason,
                max_length=1000,
                rows="4",
                placeholder="Explain why you are requesting a return or refund (10–1000 characters).",
                aria_label="Reason for return or refund request",
                width="100%",
            ),
            rx.text(
                "Submitting records a request for Admin review. No payment is processed and stock is not returned automatically.",
                color="gray",
                size="1",
            ),
            rx.hstack(
                rx.button(
                    rx.cond(
                        UserOrdersState.return_action_pending,
                        rx.hstack(rx.spinner(size="2"), rx.text("Submitting…")),
                        rx.text("Submit request"),
                    ),
                    on_click=UserOrdersState.submit_return_request,
                    disabled=UserOrdersState.return_action_pending,
                ),
                rx.button(
                    "Cancel",
                    on_click=UserOrdersState.close_return_request_form,
                    variant="soft",
                    disabled=UserOrdersState.return_action_pending,
                ),
                spacing="3",
                wrap="wrap",
            ),
            width="100%",
            align="start",
            spacing="3",
        ),
        width="100%",
    )


def _order_filter_button(label: str, category: str) -> rx.Component:
    return rx.button(
        label,
        on_click=UserOrdersState.set_order_filter(category),
        variant="soft",
        class_name=rx.cond(
            UserOrdersState.order_filter == category,
            "orders-subnav-button is-active",
            "orders-subnav-button",
        ),
    )


def _orders_subnav() -> rx.Component:
    return rx.hstack(
        _order_filter_button("In progress", "in_progress"),
        _order_filter_button("Completed", "completed"),
        _order_filter_button("Return/Refund", "return_refund"),
        _order_filter_button("Cancelled", "cancelled"),
        _order_filter_button("Rejected", "rejected"),
        width="100%",
        wrap="wrap",
        spacing="2",
        class_name="orders-subnav",
    )


def order_history_page() -> rx.Component:
    private_page = rx.vstack(
        app_toast_provider(),
        app_header(
            role="user",
            active="orders",
            logout_handler=UserOrdersState.logout,
            trailing_action=user_cart_dialog(),
        ),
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
            rx.hstack(
                rx.spacer(),
                rx.button(
                    rx.cond(UserOrdersState.is_loading_orders, "Refreshing…", "Refresh orders"),
                    on_click=UserOrdersState.refresh_orders,
                    disabled=UserOrdersState.is_loading_orders,
                    variant="soft",
                ),
                width="100%",
            ),
            rx.cond(
                UserOrdersState.is_loading_orders
                | (AuthState.pending_navigation == "orders"),
                rx.center(
                    rx.vstack(
                        rx.spinner(size="3"),
                        rx.text("Loading your order history…", color="gray"),
                        align="center",
                        spacing="3",
                    ),
                    min_height="26rem",
                    width="100%",
                    class_name="app-loading-state",
                ),
                rx.vstack(
                    rx.cond(
                        UserOrdersState.return_request_order_id != None,
                        _return_request_form(),
                        rx.fragment(),
                    ),
                    _orders_subnav(),
                    rx.cond(
                        UserOrdersState.order_filter == "completed",
                        rx.text(
                            "Orders you confirmed received stay here until a return/refund request is approved.",
                            color="gray",
                            size="2",
                            width="100%",
                        ),
                        rx.cond(
                            UserOrdersState.order_filter == "return_refund",
                            rx.text(
                                "This section shows approved return/refund requests and their details.",
                                color="gray",
                                size="2",
                                width="100%",
                            ),
                            rx.fragment(),
                        ),
                    ),
                    rx.cond(
                        UserOrdersState.filtered_orders == [],
                        rx.center(
                            rx.vstack(
                                rx.heading(
                                    rx.cond(
                                        UserOrdersState.orders == [],
                                        "No orders yet",
                                        UserOrdersState.order_filter_empty_message,
                                    ),
                                    size="4",
                                ),
                                rx.cond(
                                    UserOrdersState.orders == [],
                                    rx.text(
                                        "Orders you place will appear here.",
                                        color="gray",
                                    ),
                                    rx.fragment(),
                                ),
                                rx.cond(
                                    UserOrdersState.orders == [],
                                    user_nav_button("Browse products", "/user", "shop"),
                                    rx.fragment(),
                                ),
                                align="center",
                                spacing="3",
                            ),
                            min_height="18rem",
                            width="100%",
                            class_name="app-empty-state",
                        ),
                        rx.vstack(
                            rx.foreach(UserOrdersState.filtered_orders, _order_row),
                            width="100%",
                            align="stretch",
                            spacing="2",
                        ),
                    ),
                    width="100%",
                    align="stretch",
                    spacing="4",
                ),
            ),
            width="100%",
            max_width="48rem",
            margin_x="auto",
            align="stretch",
            padding={"initial": "1rem", "md": "2rem"},
            spacing="5",
        ),
        rx.dialog.root(
            rx.dialog.content(
                rx.hstack(
                    rx.dialog.title("Order details"),
                    rx.spacer(),
                    rx.dialog.close(rx.button("Close", variant="ghost")),
                    width="100%",
                    align="center",
                ),
                rx.dialog.description(
                    "Your saved items, order status, receipt, and available actions."
                ),
                rx.foreach(
                    UserOrdersState.filtered_orders,
                    _selected_order_detail,
                ),
                max_width="48rem",
                width="calc(100vw - 2rem)",
                max_height="90vh",
                overflow_y="auto",
                class_name="app-dialog-content",
            ),
            open=UserOrdersState.selected_order_id != None,
            on_open_change=UserOrdersState.set_order_detail_dialog_open,
        ),
        width="100%",
        min_height="100vh",
        align="start",
        spacing="0",
        class_name="app-page",
    )
    loading_page = rx.vstack(
        app_toast_provider(),
        app_header(
            role="user",
            active="orders",
            logout_handler=UserOrdersState.logout,
            trailing_action=user_cart_dialog(),
        ),
        rx.vstack(
            rx.vstack(
                rx.heading("My orders", size="7", class_name="user-page-title"),
                rx.text("Order history for your account, including saved item prices.", color="gray"),
                align="center",
                spacing="1",
                width="100%",
                text_align="center",
            ),
            rx.center(
                rx.vstack(
                    rx.spinner(size="3"),
                    rx.text("Loading your order history…", color="gray"),
                    align="center",
                    spacing="3",
                ),
                min_height="50vh",
                width="100%",
                class_name="app-loading-state",
            ),
            width="100%",
            max_width="48rem",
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
                (UserOrdersState.orders_owner_username == AuthState.username)
                | (UserOrdersState.orders_error != ""),
                private_page,
                loading_page,
            ),
            rx.center(rx.text("Access denied. Redirecting…"), min_height="100vh"),
        ),
    )
