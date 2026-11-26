"""Protected role landing pages and neutral page-load shells."""

from __future__ import annotations

import reflex as rx

from inventory_order.components.layout import app_header, loading_shell
from inventory_order.state.sales_dashboard import (
    DashboardProductRow,
    SalesDashboardState,
)
from inventory_order.state.auth import AuthState, UserHomeState
from inventory_order.state.inventory import InventoryState


def _top_selling_product(product: DashboardProductRow) -> rx.Component:
    return rx.hstack(
        rx.vstack(
            rx.text(product.name, weight="medium"),
            rx.text("SKU: ", product.sku, size="1", color="gray"),
            align="start",
            spacing="1",
        ),
        rx.spacer(),
        rx.badge(product.units_sold, " units", color_scheme="indigo", variant="soft"),
        rx.text(product.order_value_display, weight="bold"),
        width="100%",
        align="center",
        wrap="wrap",
        spacing="3",
    )


def _sales_dashboard_panel() -> rx.Component:
    return rx.vstack(
        rx.hstack(
            rx.vstack(
                rx.heading("Sales dashboard", size="5"),
                rx.text("Order totals and best-selling items.", size="2", color="gray"),
                align="start",
                spacing="1",
            ),
            rx.spacer(),
            rx.button(
                "Refresh summary",
                on_click=SalesDashboardState.refresh_dashboard,
                variant="soft",
            ),
            width="100%",
            align="center",
            wrap="wrap",
        ),
        rx.cond(
            SalesDashboardState.dashboard_sync_warning != "",
            rx.text(
                SalesDashboardState.dashboard_sync_warning,
                size="2",
                color="orange",
                role="status",
            ),
            rx.fragment(),
        ),
        rx.cond(
            SalesDashboardState.sales_projection.error != "",
            rx.text(
                SalesDashboardState.sales_projection.error,
                color="red",
                role="alert",
            ),
            rx.vstack(
                rx.grid(
                    rx.card(
                        rx.vstack(
                            rx.text("Order value today", size="2", color="gray"),
                            rx.heading(
                                SalesDashboardState.sales_projection.today_order_value_display,
                                size="7",
                            ),
                            rx.text(
                                SalesDashboardState.sales_projection.today_order_count,
                                " orders · ",
                                SalesDashboardState.sales_projection.today_label,
                                size="2",
                                color="gray",
                            ),
                            align="start",
                            spacing="2",
                        ),
                        width="100%",
                    ),
                    rx.card(
                        rx.vstack(
                            rx.text("Order value this week", size="2", color="gray"),
                            rx.heading(
                                SalesDashboardState.sales_projection.week_order_value_display,
                                size="7",
                            ),
                            rx.text(
                                SalesDashboardState.sales_projection.week_order_count,
                                " orders · ",
                                SalesDashboardState.sales_projection.week_label,
                                size="2",
                                color="gray",
                            ),
                            align="start",
                            spacing="2",
                        ),
                        width="100%",
                    ),
                    columns={"initial": "1", "md": "2"},
                    spacing="4",
                    width="100%",
                ),
                rx.card(
                    rx.vstack(
                        rx.vstack(
                            rx.heading("Top products this week", size="4"),
                            rx.text(
                                "Ranked by units ordered · ",
                                SalesDashboardState.sales_projection.week_label,
                                size="2",
                                color="gray",
                            ),
                            align="start",
                            spacing="1",
                        ),
                        rx.cond(
                            SalesDashboardState.sales_projection.top_products.length() == 0,
                            rx.text(
                                "No orders have been placed this week yet.",
                                color="gray",
                            ),
                            rx.vstack(
                                rx.foreach(
                                    SalesDashboardState.sales_projection.top_products,
                                    _top_selling_product,
                                ),
                                width="100%",
                                spacing="3",
                            ),
                        ),
                        width="100%",
                        align="start",
                        spacing="4",
                    ),
                    width="100%",
                ),
                rx.text(
                    "All figures use order totals; checkout does not process payments. "
                    "Reporting periods use Philippine time (UTC+8).",
                    size="1",
                    color="gray",
                ),
                width="100%",
                spacing="4",
            ),
        ),
        width="100%",
        spacing="4",
    )


def admin_home_page() -> rx.Component:
    private_content = rx.vstack(
        rx.toast.provider(),
        app_header(role="admin", active="dashboard", logout_handler=InventoryState.logout),
        rx.vstack(
            rx.vstack(
                rx.badge("Administration", color_scheme="indigo", variant="soft"),
                rx.heading("Admin dashboard", size="8"),
                rx.text(
                    "Manage your product catalog, stock levels, and incoming customer orders.",
                    color="gray",
                    size="3",
                ),
                align="start",
                spacing="3",
                width="100%",
            ),
            _sales_dashboard_panel(),
            rx.grid(
                rx.card(
                    rx.vstack(
                        rx.badge("INVENTORY", color_scheme="blue", variant="soft"),
                        rx.heading("Products and stock", size="5"),
                        rx.text(
                            "Search the catalog, update PHP prices, and adjust available stock. "
                            "Threshold badges help identify products that need attention.",
                            color="gray",
                        ),
                        rx.link(
                            rx.button("Open inventory", width="100%"),
                            href="/admin/inventory",
                            width="100%",
                        ),
                        align="start",
                        spacing="3",
                        width="100%",
                    ),
                    width="100%",
                ),
                rx.card(
                    rx.vstack(
                        rx.badge("ORDERS", color_scheme="green", variant="soft"),
                        rx.heading("Customer orders", size="5"),
                        rx.text(
                            "Review each order's customer, saved item prices, total, and current status.",
                            color="gray",
                        ),
                        rx.link(
                            rx.button("Review orders", variant="soft", width="100%"),
                            href="/admin/orders",
                            width="100%",
                        ),
                        align="start",
                        spacing="3",
                        width="100%",
                    ),
                    width="100%",
                ),
                columns={"initial": "1", "md": "2"},
                spacing="4",
                width="100%",
            ),
            width="100%",
            max_width="76rem",
            padding={"initial": "1.25rem", "md": "2.5rem"},
            spacing="6",
            align="start",
        ),
        width="100%",
        min_height="100vh",
        align="start",
        spacing="0",
    )
    return rx.cond(
        SalesDashboardState.auth_status == "checking",
        loading_shell("Checking Admin access…"),
        rx.cond(
            SalesDashboardState.auth_status == "admin",
            private_content,
            rx.center(rx.text("Access denied. Redirecting…"), min_height="100vh"),
        ),
    )


def user_home_page() -> rx.Component:
    private_content = rx.vstack(
        app_header(role="user", active="", logout_handler=AuthState.logout),
        rx.vstack(
            rx.heading("User account", size="7"),
            rx.text("Browse the catalog, manage your cart, and review your order history."),
            width="100%",
            max_width="72rem",
            padding="2rem",
        ),
        width="100%",
        min_height="100vh",
        align="start",
    )
    return rx.cond(
        AuthState.auth_status == "checking",
        loading_shell("Checking your account…"),
        rx.cond(
            AuthState.auth_status == "user",
            private_content,
            rx.center(rx.text("Access denied. Redirecting…"), min_height="100vh"),
        ),
    )


def user_private_view_page() -> rx.Component:
    private_content = rx.vstack(
        app_header(role="user", active="account", logout_handler=UserHomeState.logout),
        rx.vstack(
            rx.badge("Account", color_scheme="indigo", variant="soft"),
            rx.heading(
                "My account",
                size="7",
                width="100%",
                text_align="center",
                class_name="user-page-title",
            ),
            rx.text(
                "This private page is available only to your signed-in account.",
                color="gray",
                width="100%",
                text_align="center",
            ),
            rx.card(
                rx.vstack(
                    rx.text("Signed in as", color="gray", size="2"),
                    rx.heading(AuthState.username, size="5"),
                    rx.text(UserHomeState.view_message, role="status"),
                    rx.separator(),
                    rx.text("Your cart and order history are scoped to your account.", color="gray"),
                    rx.hstack(
                        rx.link(rx.button("Browse shop"), href="/user"),
                        rx.link(rx.button("View my orders", variant="soft"), href="/user/orders"),
                        wrap="wrap",
                        class_name="user-account-actions",
                    ),
                    align="start",
                    spacing="3",
                    width="100%",
                    text_align="left",
                ),
                max_width="38rem",
                width="100%",
                margin_x="auto",
            ),
            width="100%",
            max_width="40rem",
            margin_x="auto",
            padding={"initial": "1.25rem", "md": "2.5rem"},
            spacing="4",
            align="center",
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
            private_content,
            rx.center(rx.text("Access denied. Redirecting…"), min_height="100vh"),
        ),
    )
