"""Admin stock movement history page."""

from __future__ import annotations

import reflex as rx

from inventory_order.components.layout import app_header, app_toast_provider, loading_shell
from inventory_order.state.stock_history import (
    HISTORY_PAGE_SIZE,
    StockHistoryState,
    StockMovementRow,
)


def _movement_row(movement: StockMovementRow) -> rx.Component:
    return rx.table.row(
        rx.table.cell(rx.text(movement.created_at, size="2", color="gray")),
        rx.table.row_header_cell(
            rx.vstack(
                rx.text(movement.product_name, weight="bold"),
                rx.text("SKU: ", movement.sku, size="1", color="gray"),
                spacing="1",
                align="start",
            ),
        ),
        rx.table.cell(
            rx.hstack(
                rx.badge(
                    movement.movement_label,
                    color_scheme=rx.cond(
                        movement.movement_type == "sale",
                        "orange",
                        "indigo",
                    ),
                    variant="soft",
                ),
                rx.text(
                    movement.quantity_delta,
                    weight="bold",
                    color=rx.cond(
                        movement.stock_after > movement.stock_before,
                        "green",
                        "red",
                    ),
                ),
                align="center",
                spacing="2",
                wrap="wrap",
            ),
        ),
        rx.table.cell(
            rx.text(
                movement.stock_before,
                " → ",
                movement.stock_after,
                weight="bold",
                white_space="nowrap",
            ),
        ),
        rx.table.cell(rx.text(movement.actor_username)),
        rx.table.cell(
            rx.vstack(
                rx.text(movement.reason, size="2"),
                rx.cond(
                    movement.order_number != "—",
                    rx.text(
                        "Order: ",
                        movement.order_number,
                        size="1",
                        color="gray",
                        overflow_wrap="anywhere",
                    ),
                    rx.fragment(),
                ),
                align="start",
                spacing="1",
                max_width="24rem",
            ),
        ),
    )


def stock_history_page() -> rx.Component:
    private_page = rx.vstack(
        app_toast_provider(),
        app_header(
            role="admin",
            active="stock-history",
            logout_handler=StockHistoryState.logout,
        ),
        rx.vstack(
            rx.vstack(
                rx.vstack(
                    rx.heading(
                        "Stock history",
                        size="7",
                        width="100%",
                        text_align="center",
                    ),
                    rx.text(
                        "Review stock additions, corrections, and quantities sold.",
                        color="gray",
                        width="100%",
                        text_align="center",
                    ),
                    align="center",
                    spacing="1",
                    width="100%",
                ),
                width="100%",
                spacing="3",
            ),
            rx.center(
                rx.input(
                    aria_label="Search stock history",
                    placeholder="Search product, SKU, reason, admin, or order",
                    value=StockHistoryState.search_query,
                    on_change=StockHistoryState.set_search_query,
                    width="100%",
                    max_width="32rem",
                ),
                width="100%",
            ),
            rx.cond(
                StockHistoryState.is_loading_history,
                rx.center(
                    rx.vstack(
                        rx.spinner(),
                        rx.text("Loading stock history…", color="gray"),
                        align="center",
                        spacing="3",
                    ),
                    min_height="18rem",
                    width="100%",
                    class_name="app-loading-state",
                ),
                rx.cond(
                    (StockHistoryState.history_projection.error_message != "")
                    | (StockHistoryState.history_projection.total_count == 0),
                    rx.center(
                        rx.vstack(
                            rx.heading(
                                rx.cond(
                                    StockHistoryState.history_projection.error_message != "",
                                    "Stock history is unavailable",
                                    rx.cond(
                                        StockHistoryState.search_query == "",
                                        "No stock changes recorded yet",
                                        "No matching stock changes",
                                    ),
                                ),
                                size="4",
                            ),
                            rx.text(
                                rx.cond(
                                    StockHistoryState.history_projection.error_message != "",
                                    StockHistoryState.history_projection.error_message,
                                    rx.cond(
                                        StockHistoryState.search_query == "",
                                        "New stock adjustments and completed orders will appear here.",
                                        "Try a different product, SKU, reason, admin, or order number.",
                                    ),
                                ),
                                color="gray",
                                text_align="center",
                            ),
                            rx.cond(
                                StockHistoryState.history_projection.error_message != "",
                                rx.button(
                                    "Retry",
                                    on_click=StockHistoryState.load_history,
                                    variant="soft",
                                ),
                                rx.cond(
                                    StockHistoryState.search_query != "",
                                    rx.button(
                                        "Clear search",
                                        on_click=StockHistoryState.set_search_query(""),
                                        variant="soft",
                                    ),
                                    rx.fragment(),
                                ),
                            ),
                            align="center",
                            spacing="3",
                        ),
                        min_height="18rem",
                        width="100%",
                        class_name="app-empty-state",
                    ),
                    rx.vstack(
                        rx.box(
                            rx.table.root(
                                rx.table.header(
                                    rx.table.row(
                                        rx.table.column_header_cell("Date and time"),
                                        rx.table.column_header_cell("Product"),
                                        rx.table.column_header_cell("Change"),
                                        rx.table.column_header_cell("Stock before → after"),
                                        rx.table.column_header_cell("Changed by"),
                                        rx.table.column_header_cell("Reason and order"),
                                    ),
                                ),
                                rx.table.body(
                                    rx.foreach(
                                        StockHistoryState.history_projection.movements,
                                        _movement_row,
                                    ),
                                ),
                                width="100%",
                                min_width="72rem",
                                variant="surface",
                                size="2",
                            ),
                            width="100%",
                            overflow_x="auto",
                            border="1px solid var(--gray-6)",
                            border_radius="var(--radius-3)",
                        ),
                        rx.hstack(
                            rx.text(
                                "Showing ",
                                rx.cond(
                                    StockHistoryState.history_projection.total_count == 0,
                                    0,
                                    (StockHistoryState.history_page - 1)
                                    * HISTORY_PAGE_SIZE
                                    + 1,
                                ),
                                "–",
                                rx.cond(
                                    StockHistoryState.history_page
                                    * HISTORY_PAGE_SIZE
                                    > StockHistoryState.history_projection.total_count,
                                    StockHistoryState.history_projection.total_count,
                                    StockHistoryState.history_page * HISTORY_PAGE_SIZE,
                                ),
                                " of ",
                                StockHistoryState.history_projection.total_count,
                                " movements",
                                size="2",
                                color="gray",
                            ),
                            rx.spacer(),
                            rx.cond(
                                StockHistoryState.history_projection.page_count > 1,
                                rx.hstack(
                                    rx.button(
                                        "Previous",
                                        on_click=StockHistoryState.previous_history_page,
                                        variant="soft",
                                        disabled=StockHistoryState.history_page <= 1,
                                    ),
                                    rx.text(
                                        "Page ",
                                        StockHistoryState.history_page,
                                        " of ",
                                        StockHistoryState.history_projection.page_count,
                                        size="2",
                                        color="gray",
                                    ),
                                    rx.button(
                                        "Next",
                                        on_click=StockHistoryState.next_history_page,
                                        variant="soft",
                                        disabled=StockHistoryState.history_page
                                        >= StockHistoryState.history_projection.page_count,
                                    ),
                                    align="center",
                                    spacing="3",
                                ),
                                rx.fragment(),
                            ),
                            width="100%",
                            align="center",
                            wrap="wrap",
                            spacing="3",
                        ),
                        spacing="3",
                        width="100%",
                    ),
                ),
            ),
            width="100%",
            max_width="96rem",
            margin_x="auto",
            padding={"initial": "1rem", "md": "2rem"},
            spacing="5",
            align="start",
        ),
        width="100%",
        min_height="100vh",
        spacing="0",
        align="start",
        class_name="app-page",
    )
    return rx.cond(
        StockHistoryState.auth_status == "checking",
        loading_shell("Checking Admin access…"),
        rx.cond(
            StockHistoryState.auth_status == "admin",
            private_page,
            rx.center(rx.text("Access denied. Redirecting…"), min_height="100vh"),
        ),
    )
