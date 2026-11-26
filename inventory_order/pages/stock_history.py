"""Admin stock movement history page."""

from __future__ import annotations

import reflex as rx

from inventory_order.components.layout import app_header, loading_shell
from inventory_order.state.stock_history import StockMovementRow, StockHistoryState


def _movement_card(movement: StockMovementRow) -> rx.Component:
    return rx.card(
        rx.vstack(
            rx.hstack(
                rx.vstack(
                    rx.heading(movement.product_name, size="4"),
                    rx.text("SKU: ", movement.sku, size="2", color="gray"),
                    align="start",
                    spacing="1",
                ),
                rx.spacer(),
                rx.badge(movement.movement_label, color_scheme="indigo", variant="soft"),
                rx.heading(movement.quantity_delta, size="5"),
                width="100%",
                align="center",
                wrap="wrap",
            ),
            rx.grid(
                rx.vstack(
                    rx.text("Stock before", size="1", color="gray"),
                    rx.text(movement.stock_before, weight="bold"),
                    align="start",
                    spacing="1",
                ),
                rx.vstack(
                    rx.text("Stock after", size="1", color="gray"),
                    rx.text(movement.stock_after, weight="bold"),
                    align="start",
                    spacing="1",
                ),
                rx.vstack(
                    rx.text("Changed by", size="1", color="gray"),
                    rx.text(movement.actor_username),
                    align="start",
                    spacing="1",
                ),
                rx.vstack(
                    rx.text("Order", size="1", color="gray"),
                    rx.text(movement.order_number),
                    align="start",
                    spacing="1",
                ),
                columns={"initial": "2", "md": "4"},
                spacing="3",
                width="100%",
            ),
            rx.text("Reason: ", movement.reason, width="100%"),
            rx.text(movement.created_at, size="1", color="gray"),
            width="100%",
            align="start",
            spacing="3",
        ),
        width="100%",
    )


def stock_history_page() -> rx.Component:
    private_page = rx.vstack(
        rx.toast.provider(),
        app_header(
            role="admin",
            active="stock-history",
            logout_handler=StockHistoryState.logout,
        ),
        rx.vstack(
            rx.hstack(
                rx.vstack(
                    rx.heading("Stock history", size="7"),
                    rx.text(
                        "Review stock additions, corrections, and quantities sold.",
                        color="gray",
                    ),
                    align="start",
                    spacing="1",
                ),
                rx.spacer(),
                rx.button(
                    rx.cond(StockHistoryState.is_loading_history, "Refreshing…", "Refresh"),
                    on_click=StockHistoryState.refresh_history,
                    variant="soft",
                    disabled=StockHistoryState.is_loading_history,
                ),
                width="100%",
                wrap="wrap",
                align="center",
            ),
            rx.cond(
                StockHistoryState.history_error != "",
                rx.text(
                    StockHistoryState.history_error,
                    color="red",
                    role="status",
                    width="100%",
                ),
                rx.fragment(),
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
                ),
                rx.cond(
                    StockHistoryState.live_movements.length() == 0,
                    rx.center(
                        rx.vstack(
                            rx.heading("No stock changes recorded yet", size="4"),
                            rx.text(
                                "New stock adjustments and completed orders will appear here.",
                                color="gray",
                                text_align="center",
                            ),
                            align="center",
                            spacing="3",
                        ),
                        min_height="18rem",
                        width="100%",
                    ),
                    rx.vstack(
                        rx.foreach(StockHistoryState.live_movements, _movement_card),
                        width="100%",
                        spacing="3",
                    ),
                ),
            ),
            width="100%",
            max_width="76rem",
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
