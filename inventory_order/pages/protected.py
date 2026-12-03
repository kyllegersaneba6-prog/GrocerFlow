"""Protected role landing pages and neutral page-load shells."""

from __future__ import annotations

import reflex as rx

from inventory_order.components.layout import (
    app_header,
    app_toast_provider,
    content_loading_state,
    loading_shell,
)
from inventory_order.state.sales_dashboard import (
    DashboardProductRow,
    SalesDashboardState,
)
from inventory_order.pages.shop import user_cart_dialog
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
        rx.vstack(
            rx.vstack(
                rx.heading("Sales dashboard", size="5", width="100%", text_align="center"),
                rx.text(
                    "Order totals and best-selling items.",
                    size="2",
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
                            rx.text(
                                "Order value today",
                                size="2",
                                color="gray",
                                width="100%",
                                text_align="center",
                            ),
                            rx.heading(
                                SalesDashboardState.sales_projection.today_order_value_display,
                                size="7",
                                width="100%",
                                text_align="center",
                            ),
                            rx.text(
                                SalesDashboardState.sales_projection.today_order_count,
                                " orders · ",
                                SalesDashboardState.sales_projection.today_label,
                                size="2",
                                color="gray",
                                width="100%",
                                text_align="center",
                            ),
                            align="center",
                            spacing="2",
                        ),
                        width="100%",
                    ),
                    rx.card(
                        rx.vstack(
                            rx.text(
                                "Order value this week",
                                size="2",
                                color="gray",
                                width="100%",
                                text_align="center",
                            ),
                            rx.heading(
                                SalesDashboardState.sales_projection.week_order_value_display,
                                size="7",
                                width="100%",
                                text_align="center",
                            ),
                            rx.text(
                                SalesDashboardState.sales_projection.week_order_count,
                                " orders · ",
                                SalesDashboardState.sales_projection.week_label,
                                size="2",
                                color="gray",
                                width="100%",
                                text_align="center",
                            ),
                            align="center",
                            spacing="2",
                        ),
                        width="100%",
                    ),
                    rx.card(
                        rx.vstack(
                            rx.text(
                                "Order value this month",
                                size="2",
                                color="gray",
                                width="100%",
                                text_align="center",
                            ),
                            rx.heading(
                                SalesDashboardState.sales_projection.month_order_value_display,
                                size="7",
                                width="100%",
                                text_align="center",
                            ),
                            rx.text(
                                SalesDashboardState.sales_projection.month_order_count,
                                " orders · ",
                                SalesDashboardState.sales_projection.month_label,
                                size="2",
                                color="gray",
                                width="100%",
                                text_align="center",
                            ),
                            align="center",
                            spacing="2",
                        ),
                        width="100%",
                    ),
                    rx.card(
                        rx.vstack(
                            rx.text(
                                "Order value this year",
                                size="2",
                                color="gray",
                                width="100%",
                                text_align="center",
                            ),
                            rx.heading(
                                SalesDashboardState.sales_projection.year_order_value_display,
                                size="7",
                                width="100%",
                                text_align="center",
                            ),
                            rx.text(
                                SalesDashboardState.sales_projection.year_order_count,
                                " orders · ",
                                SalesDashboardState.sales_projection.year_label,
                                size="2",
                                color="gray",
                                width="100%",
                                text_align="center",
                            ),
                            align="center",
                            spacing="2",
                        ),
                        width="100%",
                    ),
                    columns={"initial": "1", "sm": "2", "lg": "4"},
                    spacing="4",
                    width="100%",
                ),
                rx.card(
                    rx.vstack(
                        rx.vstack(
                            rx.heading(
                                "Top products this week",
                                size="4",
                                width="100%",
                                text_align="center",
                            ),
                            rx.text(
                                "Ranked by units ordered · ",
                                SalesDashboardState.sales_projection.week_label,
                                size="2",
                                color="gray",
                                width="100%",
                                text_align="center",
                            ),
                            align="center",
                            spacing="1",
                            width="100%",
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
                    width="100%",
                    text_align="center",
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
        app_toast_provider(),
        app_header(role="admin", active="dashboard", logout_handler=InventoryState.logout),
        rx.vstack(
            rx.vstack(
                rx.heading(
                    "Admin dashboard",
                    size="7",
                    width="100%",
                    text_align="center",
                ),
                rx.text(
                    "Manage your product catalog, stock levels, and incoming customer orders.",
                    color="gray",
                    width="100%",
                    text_align="center",
                ),
                align="center",
                width="100%",
                spacing="1",
            ),
            rx.cond(
                AuthState.pending_navigation == "dashboard",
                content_loading_state("Loading dashboard…"),
                _sales_dashboard_panel(),
            ),
            width="100%",
            max_width="96rem",
            margin_x="auto",
            padding={"initial": "1rem", "md": "2rem"},
            spacing="5",
            align="center",
        ),
        width="100%",
        min_height="100vh",
        align="start",
        spacing="0",
        class_name="app-page",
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
        app_header(
            role="user",
            active="",
            logout_handler=AuthState.logout,
            trailing_action=user_cart_dialog(),
        ),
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
        app_toast_provider(),
        app_header(
            role="user",
            active="account",
            logout_handler=UserHomeState.logout,
            trailing_action=user_cart_dialog(),
        ),
        rx.cond(
            (AuthState.pending_navigation == "account") | UserHomeState.account_loading,
            rx.center(
                rx.vstack(
                    rx.spinner(size="3"),
                    rx.text("Loading your account…", color="gray"),
                    align="center",
                    spacing="3",
                ),
                min_height="65vh",
                width="100%",
                class_name="app-loading-state",
            ),
            rx.cond(
                UserHomeState.account_load_error != "",
                rx.vstack(
                    rx.heading("My account", size="7"),
                    rx.text(UserHomeState.account_load_error, color="red", role="alert"),
                    rx.button(
                        "Retry",
                        on_click=UserHomeState.load_user_home,
                        variant="soft",
                    ),
                    width="100%",
                    max_width="48rem",
                    margin_x="auto",
                    padding="2rem",
                    align="center",
                    spacing="4",
                ),
                rx.vstack(
                    rx.heading(
                        "My account",
                        size="7",
                        width="100%",
                        text_align="center",
                        class_name="user-page-title",
                    ),
                    rx.text(
                        "Update your account details or change your password.",
                        color="gray",
                        width="100%",
                        text_align="center",
                    ),
                    rx.grid(
                        rx.card(
                            rx.form(
                                rx.vstack(
                                    rx.vstack(
                                        rx.heading("Account details", size="5"),
                                        rx.text(
                                            "Your username is shown on your account. You will confirm your current password before saving changes.",
                                            size="2",
                                            color="gray",
                                        ),
                                        align="start",
                                        spacing="1",
                                        width="100%",
                                    ),
                                    rx.vstack(
                                        rx.el.label(
                                            "Username",
                                            html_for="account-username",
                                            class_name="form-label",
                                        ),
                                        rx.input(
                                            id="account-username",
                                            name="username",
                                            value=UserHomeState.profile_username,
                                            on_change=UserHomeState.set_profile_username,
                                            min_length=3,
                                            max_length=64,
                                            required=True,
                                            aria_label="Username",
                                            width="100%",
                                        ),
                                        align="start",
                                        spacing="1",
                                        width="100%",
                                    ),
                                    rx.vstack(
                                        rx.el.label(
                                            "Email (optional)",
                                            html_for="account-email",
                                            class_name="form-label",
                                        ),
                                        rx.input(
                                            id="account-email",
                                            name="email",
                                            type="email",
                                            value=UserHomeState.profile_email,
                                            on_change=UserHomeState.set_profile_email,
                                            max_length=255,
                                            aria_label="Email (optional)",
                                            width="100%",
                                        ),
                                        align="start",
                                        spacing="1",
                                        width="100%",
                                    ),
                                    rx.button(
                                        rx.cond(
                                            UserHomeState.profile_saving,
                                            rx.hstack(
                                                rx.spinner(size="1"),
                                                rx.text("Saving…"),
                                                spacing="2",
                                            ),
                                            "Save account details",
                                        ),
                                        type="submit",
                                        disabled=UserHomeState.profile_saving,
                                        width="100%",
                                    ),
                                    width="100%",
                                    align="start",
                                    spacing="4",
                                ),
                                on_submit=UserHomeState.begin_profile_save,
                                reset_on_submit=False,
                                width="100%",
                            ),
                            width="100%",
                        ),
                        rx.card(
                            rx.form(
                                rx.vstack(
                                    rx.vstack(
                                        rx.heading("Change password", size="5"),
                                        rx.text(
                                            "Use at least 12 characters. Other signed-in sessions will be logged out after a change.",
                                            size="2",
                                            color="gray",
                                        ),
                                        align="start",
                                        spacing="1",
                                        width="100%",
                                    ),
                                    rx.vstack(
                                        rx.el.label(
                                            "Current password",
                                            html_for="password-current",
                                            class_name="form-label",
                                        ),
                                        rx.input(
                                            id="password-current",
                                            name="current_password",
                                            type="password",
                                            required=True,
                                            max_length=256,
                                            aria_label="Current password",
                                            width="100%",
                                        ),
                                        align="start",
                                        spacing="1",
                                        width="100%",
                                    ),
                                    rx.vstack(
                                        rx.el.label(
                                            "New password",
                                            html_for="password-new",
                                            class_name="form-label",
                                        ),
                                        rx.input(
                                            id="password-new",
                                            name="new_password",
                                            type="password",
                                            min_length=12,
                                            max_length=256,
                                            required=True,
                                            aria_label="New password",
                                            width="100%",
                                        ),
                                        align="start",
                                        spacing="1",
                                        width="100%",
                                    ),
                                    rx.vstack(
                                        rx.el.label(
                                            "Confirm new password",
                                            html_for="password-confirm",
                                            class_name="form-label",
                                        ),
                                        rx.input(
                                            id="password-confirm",
                                            name="confirm_password",
                                            type="password",
                                            min_length=12,
                                            max_length=256,
                                            required=True,
                                            aria_label="Confirm new password",
                                            width="100%",
                                        ),
                                        align="start",
                                        spacing="1",
                                        width="100%",
                                    ),
                                    rx.button(
                                        rx.cond(
                                            UserHomeState.password_saving,
                                            rx.hstack(
                                                rx.spinner(size="1"),
                                                rx.text("Updating…"),
                                                spacing="2",
                                            ),
                                            "Change password",
                                        ),
                                        type="submit",
                                        disabled=UserHomeState.password_saving,
                                        width="100%",
                                    ),
                                    width="100%",
                                    align="start",
                                    spacing="4",
                                ),
                                on_submit=UserHomeState.change_password,
                                reset_on_submit=True,
                                width="100%",
                            ),
                            width="100%",
                        ),
                        columns={"initial": "1", "md": "1"},
                        spacing="4",
                        width="100%",
                    ),
                    rx.dialog.root(
                        rx.dialog.content(
                            rx.dialog.title("Confirm account changes"),
                            rx.dialog.description(
                                "Enter your current password to save your account details."
                            ),
                            rx.form(
                                rx.vstack(
                                    rx.vstack(
                                        rx.el.label(
                                            "Current password",
                                            html_for="profile-current-password",
                                            class_name="form-label",
                                        ),
                                        rx.input(
                                            id="profile-current-password",
                                            name="current_password",
                                            type="password",
                                            value=UserHomeState.profile_current_password,
                                            on_change=UserHomeState.set_profile_current_password,
                                            required=True,
                                            max_length=256,
                                            aria_label="Current password to confirm profile changes",
                                            width="100%",
                                        ),
                                        align="start",
                                        spacing="1",
                                        width="100%",
                                    ),
                                    rx.hstack(
                                        rx.dialog.close(
                                            rx.button(
                                                "Cancel",
                                                type="button",
                                                variant="soft",
                                            ),
                                        ),
                                        rx.button(
                                            rx.cond(
                                                UserHomeState.profile_saving,
                                                rx.hstack(
                                                    rx.spinner(size="1"),
                                                    rx.text("Saving…"),
                                                    spacing="2",
                                                ),
                                                "Save account details",
                                            ),
                                            type="submit",
                                            disabled=UserHomeState.profile_saving,
                                        ),
                                        justify="end",
                                        width="100%",
                                    ),
                                    width="100%",
                                    align="start",
                                    spacing="4",
                                ),
                                on_submit=UserHomeState.save_profile,
                                reset_on_submit=False,
                                width="100%",
                            ),
                            max_width="28rem",
                            width="calc(100vw - 2rem)",
                            class_name="app-dialog-content",
                        ),
                        open=UserHomeState.profile_confirm_open,
                        on_open_change=UserHomeState.set_profile_confirm_open,
                    ),
                    width="100%",
                    max_width="48rem",
                    margin_x="auto",
                    padding={"initial": "1.25rem", "md": "2.5rem"},
                    spacing="4",
                    align="center",
                ),
            ),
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
