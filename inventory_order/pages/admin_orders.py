"""Responsive Admin order list with customer, snapshot details and status actions."""

from __future__ import annotations

import reflex as rx

from inventory_order.components.layout import (
    app_header,
    app_toast_provider,
    content_loading_state,
    loading_shell,
)
from inventory_order.components.order_timeline import order_status_timeline
from inventory_order.state.admin_orders import (
    ADMIN_ORDER_PAGE_SIZE,
    AdminOrderView,
    AdminOrdersState,
    AdminReturnRequestView,
)
from inventory_order.state.auth import AuthState


def _admin_order_details(order: AdminOrderView) -> rx.Component:
    return rx.card(
        rx.vstack(
            rx.vstack(
                rx.vstack(
                    rx.heading(
                        order.order_number,
                        size="4",
                        width="100%",
                        text_align="center",
                    ),
                    rx.text(
                        "Placed ",
                        order.created_at_display,
                        color="gray",
                        size="2",
                        width="100%",
                        text_align="center",
                    ),
                    rx.cond(
                        order.cancelled_by_display != "",
                        rx.text(
                            rx.cond(order.is_rejected, "Rejected by ", "Cancelled by "),
                            order.cancelled_by_display,
                            color="gray",
                            size="2",
                            width="100%",
                            text_align="center",
                        ),
                        rx.fragment(),
                    ),
                    align="center",
                    spacing="1",
                    width="100%",
                ),
                rx.hstack(
                    rx.spacer(),
                    rx.cond(
                        order.return_status != "",
                        rx.badge(
                            rx.cond(
                                order.return_status == "returned",
                                "Returned",
                                rx.cond(
                                    order.return_status == "partially_returned",
                                    "Partially returned",
                                    "Return approved",
                                ),
                            ),
                            color_scheme=rx.cond(
                                order.return_status == "returned",
                                "green",
                                "purple",
                            ),
                            variant="soft",
                        ),
                        rx.fragment(),
                    ),
                    rx.badge(
                        rx.cond(order.is_rejected, "Rejected", order.status.title()),
                        color_scheme=rx.cond(
                            order.status == "cancelled",
                            "red",
                            rx.cond(order.status == "completed", "green", "blue"),
                        ),
                        variant="soft",
                    ),
                    width="100%",
                ),
                width="100%",
                spacing="2",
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
                columns={"initial": "1"},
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
            rx.cond(
                order.status_history.length() > 0,
                order_status_timeline(order.status_history),
                rx.fragment(),
            ),
            rx.separator(),
            rx.grid(
                rx.text("Last updated: ", order.updated_at_display, color="gray", size="2"),
                rx.vstack(
                    rx.cond(
                        order.status == "cancelled",
                        rx.badge(
                            rx.cond(
                                order.is_rejected,
                                "Rejected — stock returned",
                                "Cancelled — stock returned",
                            ),
                            color_scheme="red",
                            variant="soft",
                        ),
                        rx.cond(
                            order.status == "pending",
                            rx.vstack(
                                rx.text("Decision required", weight="medium"),
                                rx.hstack(
                                    rx.button(
                                        "Accept order",
                                        on_click=AdminOrdersState.accept_order(
                                            order.order_id
                                        ),
                                        disabled=AdminOrdersState.order_action_pending,
                                    ),
                                    rx.alert_dialog.root(
                                        rx.alert_dialog.trigger(
                                            rx.button(
                                                "Reject order",
                                                variant="soft",
                                                color_scheme="red",
                                                disabled=AdminOrdersState.order_action_pending,
                                            )
                                        ),
                                        rx.alert_dialog.content(
                                            rx.alert_dialog.title("Reject this order?"),
                                            rx.alert_dialog.description(
                                                "The user will be notified, and all reserved item quantities will be returned to inventory. This cannot be undone."
                                            ),
                                            rx.hstack(
                                                rx.alert_dialog.cancel(
                                                    rx.button("Keep order", variant="soft")
                                                ),
                                                rx.alert_dialog.action(
                                                    rx.button(
                                                        "Confirm rejection",
                                                        on_click=AdminOrdersState.reject_pending_order(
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
                                            class_name="app-dialog-content",
                                        ),
                                    ),
                                    spacing="2",
                                    wrap="wrap",
                                ),
                                align="start",
                                spacing="2",
                            ),
                            rx.vstack(
                                rx.text(
                                    rx.cond(
                                        order.status == "processing",
                                        "Accepted — waiting for the user to confirm receipt.",
                                        "The user confirmed receipt of this order.",
                                    ),
                                    color="gray",
                                    size="2",
                                ),
                                align="start",
                                spacing="2",
                            ),
                        ),
                    ),
                    align="start",
                    spacing="1",
                ),
                columns={"initial": "1"},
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


def _admin_order_row(order: AdminOrderView) -> rx.Component:
    """Show the customer and order summary while keeping the list compact."""
    return rx.card(
        rx.hstack(
            rx.vstack(
                rx.text(order.customer_username, weight="bold"),
                rx.cond(
                    order.customer_email != "",
                    rx.text(order.customer_email, color="gray", size="2"),
                    rx.fragment(),
                ),
                rx.text(
                    order.order_number,
                    " · ",
                    order.created_at_display,
                    color="gray",
                    size="2",
                ),
                align="start",
                spacing="1",
                min_width="0",
                flex="1",
            ),
            rx.cond(
                order.return_status != "",
                rx.badge(
                    rx.cond(
                        order.return_status == "returned",
                        "Returned",
                        rx.cond(
                            order.return_status == "partially_returned",
                            "Partially returned",
                            "Return approved",
                        ),
                    ),
                    color_scheme=rx.cond(
                        order.return_status == "returned",
                        "green",
                        "purple",
                    ),
                    variant="soft",
                ),
                rx.fragment(),
            ),
            rx.badge(
                rx.cond(order.is_rejected, "Rejected", order.status.title()),
                color_scheme=rx.cond(
                    order.status == "cancelled",
                    "red",
                    rx.cond(order.status == "completed", "green", "blue"),
                ),
                variant="soft",
            ),
            rx.text(order.total_display, weight="bold"),
            rx.button(
                "View",
                on_click=AdminOrdersState.open_order_details(order.order_id),
                variant="soft",
                size="2",
                aria_label=f"View order {order.order_number} for {order.customer_username}",
            ),
            align="center",
            width="100%",
            wrap="wrap",
            spacing="3",
        ),
        width="100%",
        class_name="admin-order-row",
    )


def _selected_admin_order_detail(order: AdminOrderView) -> rx.Component:
    return rx.cond(
        AdminOrdersState.selected_order_id == order.order_id,
        _admin_order_details(order),
        rx.fragment(),
    )


def _return_receipt_history_item(
    history: AdminReturnReceiptHistoryView,
) -> rx.Component:
    return rx.vstack(
        rx.text("Received ", history.received_at_display, " by ", history.received_by_username, size="2"),
        rx.text(history.items_summary, color="gray", size="2", white_space="pre-wrap"),
        align="start",
        spacing="1",
        width="100%",
        padding="0.75rem",
        border="1px solid var(--gray-6)",
        border_radius="var(--radius-3)",
    )


def _admin_return_request_details(request: AdminReturnRequestView) -> rx.Component:
    return rx.card(
        rx.vstack(
            rx.vstack(
                rx.vstack(
                    rx.heading(
                        "Order ",
                        request.order_number,
                        size="4",
                        width="100%",
                        text_align="center",
                    ),
                    rx.text(
                        "Requested ",
                        request.requested_at_display,
                        color="gray",
                        size="2",
                        width="100%",
                        text_align="center",
                    ),
                    align="center",
                    spacing="1",
                    width="100%",
                ),
                rx.hstack(
                    rx.spacer(),
                    rx.badge(
                        request.status.title(),
                        color_scheme=rx.cond(
                            request.status == "approved",
                            "green",
                            rx.cond(request.status == "rejected", "red", "orange"),
                        ),
                        variant="soft",
                    ),
                    width="100%",
                ),
                width="100%",
                spacing="2",
            ),
            rx.separator(),
            rx.cond(
                request.status == "approved",
                rx.vstack(
                    rx.hstack(
                        rx.text("Physical return progress", weight="bold"),
                        rx.spacer(),
                        rx.badge(
                            rx.cond(
                                request.return_complete,
                                "Returned",
                                rx.cond(
                                    request.received_quantity > 0,
                                    "Partially received",
                                    "Awaiting items",
                                ),
                            ),
                            color_scheme=rx.cond(
                                request.return_complete,
                                "green",
                                rx.cond(request.received_quantity > 0, "orange", "gray"),
                            ),
                            variant="soft",
                        ),
                        width="100%",
                        align="center",
                    ),
                    rx.text(
                        request.received_quantity,
                        " of ",
                        request.expected_quantity,
                        " ordered units received",
                        color="gray",
                        size="2",
                    ),
                    align="start",
                    spacing="2",
                    width="100%",
                ),
                rx.fragment(),
            ),
            rx.vstack(
                rx.text("Customer", weight="bold"),
                rx.text(request.customer_username),
                rx.cond(
                    request.customer_email != "",
                    rx.text(request.customer_email, color="gray", size="2"),
                    rx.fragment(),
                ),
                align="start",
                spacing="1",
            ),
            rx.vstack(
                rx.text("Customer's reason", weight="bold"),
                rx.text(request.reason, white_space="pre-wrap", width="100%"),
                align="start",
                spacing="1",
                width="100%",
            ),
            rx.cond(
                request.admin_note != "",
                rx.vstack(
                    rx.text("Admin decision note", weight="bold"),
                    rx.text(request.admin_note, white_space="pre-wrap", width="100%"),
                    rx.text(
                        "Reviewed by ",
                        request.reviewed_by_username,
                        " · ",
                        request.reviewed_at_display,
                        color="gray",
                        size="2",
                    ),
                    align="start",
                    spacing="1",
                    width="100%",
                ),
                rx.cond(
                    request.status != "pending",
                    rx.text(
                        "Reviewed by ",
                        request.reviewed_by_username,
                        " · ",
                        request.reviewed_at_display,
                        color="gray",
                        size="2",
                    ),
                    rx.fragment(),
                ),
            ),
            rx.cond(
                request.receipt_history.length() > 0,
                rx.vstack(
                    rx.text("Receipt history", weight="bold"),
                    rx.foreach(request.receipt_history, _return_receipt_history_item),
                    align="start",
                    spacing="2",
                    width="100%",
                ),
                rx.fragment(),
            ),
            rx.cond(
                (request.status == "approved") & ~request.return_complete,
                rx.button(
                    rx.cond(
                        AdminOrdersState.return_receipt_pending,
                        rx.hstack(rx.spinner(size="2"), rx.text("Loading…")),
                        "Record received items",
                    ),
                    on_click=AdminOrdersState.open_return_receipt_form(request.request_id),
                    variant="soft",
                    disabled=AdminOrdersState.return_receipt_pending,
                ),
                rx.fragment(),
            ),
            align="start",
            spacing="3",
            width="100%",
        ),
        width="100%",
    )


def _admin_return_request_row(request: AdminReturnRequestView) -> rx.Component:
    """Show only the customer and request identifiers in the growing request list."""
    return rx.card(
        rx.hstack(
            rx.vstack(
                rx.text(request.customer_username, weight="bold"),
                rx.cond(
                    request.customer_email != "",
                    rx.text(request.customer_email, color="gray", size="2"),
                    rx.fragment(),
                ),
                rx.text(
                    "Order ",
                    request.order_number,
                    " · Requested ",
                    request.requested_at_display,
                    color="gray",
                    size="2",
                ),
                align="start",
                spacing="1",
                min_width="0",
                flex="1",
            ),
            rx.badge(
                request.status.title(),
                color_scheme=rx.cond(
                    request.status == "approved",
                    "green",
                    rx.cond(request.status == "rejected", "red", "orange"),
                ),
                variant="soft",
            ),
            rx.button(
                "View",
                on_click=AdminOrdersState.open_return_request_review(
                    request.request_id
                ),
                variant="soft",
                size="2",
                aria_label=f"View return/refund request for {request.customer_username}",
            ),
            align="center",
            width="100%",
            wrap="wrap",
            spacing="3",
        ),
        width="100%",
        class_name="return-request-row",
    )


def _return_receipt_item(item: AdminReturnReceiptItemView) -> rx.Component:
    return rx.card(
        rx.vstack(
            rx.heading(item.name, size="3"),
            rx.text("SKU: ", item.sku, color="gray", size="2"),
            rx.text(
                "Ordered ",
                item.ordered_quantity,
                " · Previously received ",
                item.previously_received,
                " · Remaining ",
                item.remaining_quantity,
                color="gray",
                size="2",
            ),
            rx.grid(
                rx.vstack(
                    rx.text("Received now", weight="medium", size="2"),
                    rx.input(
                        type="number",
                        min="0",
                        max=item.remaining_quantity,
                        value=item.received_now,
                        on_change=lambda value: AdminOrdersState.set_return_receipt_received(
                            item.order_item_id, value
                        ),
                        aria_label=f"Received quantity for {item.name}",
                        width="100%",
                    ),
                    align="start",
                    spacing="1",
                    width="100%",
                ),
                rx.vstack(
                    rx.text("Restock (saleable)", weight="medium", size="2"),
                    rx.input(
                        type="number",
                        min="0",
                        max=item.remaining_quantity,
                        value=item.restock_now,
                        on_change=lambda value: AdminOrdersState.set_return_receipt_restock(
                            item.order_item_id, value
                        ),
                        aria_label=f"Restock quantity for {item.name}",
                        width="100%",
                    ),
                    align="start",
                    spacing="1",
                    width="100%",
                ),
                columns={"initial": "1", "sm": "2"},
                width="100%",
                spacing="3",
            ),
            width="100%",
            align="start",
            spacing="2",
        ),
        width="100%",
    )


def _return_receipt_form() -> rx.Component:
    return rx.card(
        rx.vstack(
            rx.heading(
                "Record returned items · Order ",
                AdminOrdersState.receipt_order_number,
                size="4",
                width="100%",
                text_align="center",
            ),
            rx.text(
                "Enter quantities physically received. Choose how many are saleable and should return to stock; other received units are audited without changing inventory.",
                color="gray",
                size="2",
                width="100%",
                text_align="center",
            ),
            rx.foreach(AdminOrdersState.return_receipt_items, _return_receipt_item),
            rx.hstack(
                rx.button(
                    rx.cond(
                        AdminOrdersState.return_receipt_pending,
                        rx.hstack(rx.spinner(size="2"), rx.text("Saving…")),
                        "Record receipt",
                    ),
                    on_click=AdminOrdersState.save_return_receipt,
                    disabled=AdminOrdersState.return_receipt_pending,
                ),
                rx.button(
                    "Cancel",
                    on_click=AdminOrdersState.close_return_receipt_form,
                    variant="ghost",
                    disabled=AdminOrdersState.return_receipt_pending,
                ),
                spacing="3",
                wrap="wrap",
            ),
            width="100%",
            align="stretch",
            spacing="3",
        ),
        width="100%",
    )


def _return_request_review_form() -> rx.Component:
    return rx.card(
        rx.vstack(
            rx.heading(
                "Review return/refund request",
                size="4",
                width="100%",
                text_align="center",
            ),
            rx.text(
                "Request #",
                AdminOrdersState.selected_return_request_id,
                " · Add a note. A rejection requires a reason.",
                color="gray",
                size="2",
                width="100%",
                text_align="center",
            ),
            rx.text_area(
                value=AdminOrdersState.return_review_note,
                on_change=AdminOrdersState.set_return_review_note,
                max_length=1000,
                rows="3",
                placeholder="Decision note (required when rejecting).",
                aria_label="Admin return/refund review note",
                width="100%",
            ),
            rx.text(
                "Approval records the decision. Record items after physical receipt; only saleable units are restocked.",
                color="gray",
                size="1",
                width="100%",
                text_align="center",
            ),
            rx.hstack(
                rx.button(
                    rx.cond(
                        AdminOrdersState.return_review_pending,
                        rx.hstack(rx.spinner(size="2"), rx.text("Saving…")),
                        rx.text("Approve request"),
                    ),
                    on_click=AdminOrdersState.review_return_request("approved"),
                    disabled=AdminOrdersState.return_review_pending,
                ),
                rx.button(
                    "Reject request",
                    on_click=AdminOrdersState.review_return_request("rejected"),
                    variant="soft",
                    color_scheme="red",
                    disabled=AdminOrdersState.return_review_pending,
                ),
                rx.button(
                    "Close",
                    on_click=AdminOrdersState.close_return_request_review,
                    variant="ghost",
                    disabled=AdminOrdersState.return_review_pending,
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


def _selected_return_request_detail(request: AdminReturnRequestView) -> rx.Component:
    return rx.cond(
        AdminOrdersState.selected_return_request_id == request.request_id,
        rx.vstack(
            _admin_return_request_details(request),
            rx.cond(
                request.status == "pending",
                _return_request_review_form(),
                rx.fragment(),
            ),
            width="100%",
            align="stretch",
            spacing="3",
        ),
        rx.fragment(),
    )


def _admin_section_button(label: str, section: str) -> rx.Component:
    return rx.button(
        label,
        on_click=AdminOrdersState.set_active_section(section),
        variant="soft",
        class_name=rx.cond(
            AdminOrdersState.active_section == section,
            "orders-subnav-button is-active",
            "orders-subnav-button",
        ),
    )


def admin_orders_page() -> rx.Component:
    private_page = rx.vstack(
        app_toast_provider(),
        app_header(role="admin", active="orders", logout_handler=AdminOrdersState.logout),
        rx.vstack(
            rx.vstack(
                rx.vstack(
                    rx.heading(
                        "Orders",
                        size="7",
                        width="100%",
                        text_align="center",
                    ),
                    rx.text(
                        "Review customer orders and return/refund requests.",
                        color="gray",
                        width="100%",
                        text_align="center",
                    ),
                    rx.text(
                        "New checkouts and request changes appear automatically.",
                        color="gray",
                        size="2",
                        width="100%",
                        text_align="center",
                    ),
                    align="center",
                    spacing="2",
                    width="100%",
                ),
                rx.hstack(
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
                    width="100%",
                    wrap="wrap",
                ),
                width="100%",
                spacing="3",
            ),
            rx.cond(
                AdminOrdersState.orders_error != "",
                rx.text(AdminOrdersState.orders_error, color="red", role="alert"),
                rx.fragment(),
            ),
            rx.cond(
                AdminOrdersState.is_loading_orders
                | (AuthState.pending_navigation == "orders"),
                content_loading_state("Loading orders…"),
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
                    rx.vstack(
                        rx.hstack(
                            _admin_section_button("Orders", "orders"),
                            _admin_section_button(
                                "Return/Refund requests", "return_requests"
                            ),
                            width="100%",
                            wrap="wrap",
                            spacing="2",
                            class_name="orders-subnav",
                        ),
                        rx.cond(
                            AdminOrdersState.active_section == "orders",
                            rx.vstack(
                                rx.input(
                                    aria_label="Search orders",
                                    placeholder="Search order number, customer, email, product, or SKU",
                                    value=AdminOrdersState.order_search_query,
                                    on_change=AdminOrdersState.set_order_search_query,
                                    width="100%",
                                    max_width="32rem",
                                ),
                                rx.select.root(
                                    rx.select.trigger(
                                        placeholder="Filter orders by status",
                                        width="100%",
                                    ),
                                    rx.select.content(
                                        rx.select.item("All orders", value="all"),
                                        rx.select.item("Pending", value="pending"),
                                        rx.select.item("Processing", value="processing"),
                                        rx.select.item("Completed", value="completed"),
                                        rx.select.item("Cancelled", value="cancelled"),
                                        rx.select.item("Rejected", value="rejected"),
                                        rx.select.item("Returned", value="returned"),
                                    ),
                                    value=AdminOrdersState.order_status_filter,
                                    on_change=AdminOrdersState.set_order_status_filter,
                                    width="100%",
                                    max_width="32rem",
                                ),
                                rx.hstack(
                                    rx.text(
                                        "Showing ",
                                        rx.cond(
                                            AdminOrdersState.order_projection.total_count == 0,
                                            0,
                                            (
                                                AdminOrdersState.order_projection.current_page
                                                - 1
                                            )
                                            * ADMIN_ORDER_PAGE_SIZE
                                            + 1,
                                        ),
                                        "–",
                                        rx.cond(
                                            AdminOrdersState.order_projection.current_page
                                            * ADMIN_ORDER_PAGE_SIZE
                                            > AdminOrdersState.order_projection.total_count,
                                            AdminOrdersState.order_projection.total_count,
                                            AdminOrdersState.order_projection.current_page
                                            * ADMIN_ORDER_PAGE_SIZE,
                                        ),
                                        " of ",
                                        AdminOrdersState.order_projection.total_count,
                                        " orders",
                                        size="2",
                                        color="gray",
                                    ),
                                    rx.spacer(),
                                    rx.cond(
                                        (AdminOrdersState.order_search_query != "")
                                        | (AdminOrdersState.order_status_filter != "all"),
                                        rx.button(
                                            "Clear filters",
                                            on_click=AdminOrdersState.clear_order_filters,
                                            variant="ghost",
                                            size="2",
                                        ),
                                        rx.fragment(),
                                    ),
                                    width="100%",
                                    max_width="48rem",
                                    align="center",
                                    wrap="wrap",
                                ),
                                align="center",
                                spacing="2",
                                width="100%",
                            ),
                            rx.fragment(),
                        ),
                        rx.cond(
                            AdminOrdersState.active_section == "orders",
                            rx.cond(
                                AdminOrdersState.order_projection.orders.length() == 0,
                                rx.center(
                                    rx.vstack(
                                        rx.heading(
                                            rx.cond(
                                                (AdminOrdersState.order_status_filter == "all")
                                                & (AdminOrdersState.order_search_query == ""),
                                                "No orders yet",
                                                "No orders match these filters",
                                            ),
                                            size="4",
                                        ),
                                        rx.text(
                                            rx.cond(
                                                (AdminOrdersState.order_status_filter == "all")
                                                & (AdminOrdersState.order_search_query == ""),
                                                "Orders appear here after Users complete checkout.",
                                                "Try clearing the search or choosing a different status.",
                                            ),
                                            color="gray",
                                        ),
                                        align="center",
                                        spacing="3",
                                    ),
                                    min_height="18rem",
                                    width="100%",
                                    class_name="app-empty-state",
                                ),
                                rx.vstack(
                                    rx.foreach(
                                        AdminOrdersState.order_projection.orders,
                                        _admin_order_row,
                                    ),
                                    rx.cond(
                                        AdminOrdersState.order_projection.page_count > 1,
                                        rx.hstack(
                                            rx.button(
                                                "Previous",
                                                on_click=AdminOrdersState.previous_order_page,
                                                variant="soft",
                                                disabled=AdminOrdersState.order_projection.current_page
                                                <= 1,
                                            ),
                                            rx.text(
                                                "Page ",
                                                AdminOrdersState.order_projection.current_page,
                                                " of ",
                                                AdminOrdersState.order_projection.page_count,
                                                size="2",
                                                color="gray",
                                            ),
                                            rx.button(
                                                "Next",
                                                on_click=AdminOrdersState.next_order_page,
                                                variant="soft",
                                                disabled=AdminOrdersState.order_projection.current_page
                                                >= AdminOrdersState.order_projection.page_count,
                                            ),
                                            justify="center",
                                            align="center",
                                            spacing="3",
                                            width="100%",
                                        ),
                                        rx.fragment(),
                                    ),
                                    rx.dialog.root(
                                        rx.dialog.content(
                                            rx.hstack(
                                                rx.dialog.title("Order details"),
                                                rx.spacer(),
                                                rx.dialog.close(
                                                    rx.button(
                                                        "Close",
                                                        variant="ghost",
                                                    )
                                                ),
                                                width="100%",
                                                align="center",
                                            ),
                                            rx.dialog.description(
                                                "Customer, item, total, status history, and order actions."
                                            ),
                                            rx.foreach(
                                                AdminOrdersState.order_projection.orders,
                                                _selected_admin_order_detail,
                                            ),
                                            max_width="56rem",
                                            width="calc(100vw - 2rem)",
                                            max_height="90vh",
                                            overflow_y="auto",
                                            class_name="app-dialog-content",
                                        ),
                                        open=(
                                            AdminOrdersState.selected_order_id != None
                                        ),
                                        on_open_change=AdminOrdersState.set_order_detail_dialog_open,
                                    ),
                                    width="100%",
                                    max_width="48rem",
                                    align="stretch",
                                    spacing="4",
                                ),
                            ),
                            rx.vstack(
                                rx.cond(
                                    AdminOrdersState.selected_receipt_request_id != None,
                                    _return_receipt_form(),
                                    rx.fragment(),
                                ),
                                rx.cond(
                                    AdminOrdersState.order_projection.return_requests.length()
                                    == 0,
                                    rx.center(
                                        rx.vstack(
                                            rx.heading(
                                                "No return/refund requests yet",
                                                size="4",
                                            ),
                                            rx.text(
                                                "Requests submitted by Users will appear here.",
                                                color="gray",
                                            ),
                                            align="center",
                                            spacing="3",
                                        ),
                                        min_height="18rem",
                                        width="100%",
                                        class_name="app-empty-state",
                                    ),
                                    rx.vstack(
                                        rx.foreach(
                                            AdminOrdersState.order_projection.return_requests,
                                            _admin_return_request_row,
                                        ),
                                        width="100%",
                                        max_width="48rem",
                                        align="stretch",
                                        spacing="4",
                                    ),
                                ),
                                rx.dialog.root(
                                    rx.dialog.content(
                                        rx.hstack(
                                            rx.dialog.title(
                                                "Return/refund request details"
                                            ),
                                            rx.spacer(),
                                            rx.dialog.close(
                                                rx.button(
                                                    "Close",
                                                    variant="ghost",
                                                )
                                            ),
                                            width="100%",
                                            align="center",
                                        ),
                                        rx.dialog.description(
                                            "Review the customer, order, request reason, and return history."
                                        ),
                                        rx.foreach(
                                            AdminOrdersState.order_projection.return_requests,
                                            _selected_return_request_detail,
                                        ),
                                        max_width="52rem",
                                        width="calc(100vw - 2rem)",
                                        max_height="90vh",
                                        overflow_y="auto",
                                        class_name="app-dialog-content",
                                    ),
                                    open=(
                                        AdminOrdersState.selected_return_request_id
                                        != None
                                    ),
                                    on_open_change=AdminOrdersState.set_return_request_dialog_open,
                                ),
                                width="100%",
                                align="stretch",
                                spacing="4",
                            ),
                        ),
                        width="100%",
                        align="stretch",
                        spacing="4",
                    ),
                ),
            ),
            width="100%",
            max_width="48rem",
            margin_x="auto",
            align="start",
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
        loading_shell("Checking Admin access…"),
        rx.cond(
            AuthState.auth_status == "admin",
            private_page,
            rx.center(rx.text("Access denied. Redirecting…"), min_height="100vh"),
        ),
    )
