"""Shared page navigation and neutral loading presentation."""

from __future__ import annotations

from typing import Any, Literal

import reflex as rx

from inventory_order.state.auth import AuthState

Role = Literal["admin", "user"]


def _logout_confirmation(logout_handler: Any) -> rx.Component:
    """Show an explicit cancel/confirm step before ending the session."""
    return rx.alert_dialog.root(
        rx.alert_dialog.trigger(
            rx.button(
                "Log out",
                variant="soft",
                color_scheme="red",
                width="100%",
                class_name="app-logout-button",
            )
        ),
        rx.alert_dialog.content(
            rx.alert_dialog.title("Log out of your account?"),
            rx.alert_dialog.description(
                "Are you sure you want to log out? You can sign in again anytime."
            ),
            rx.hstack(
                rx.alert_dialog.cancel(rx.button("Cancel", variant="soft")),
                rx.alert_dialog.action(
                    rx.button("Log out", on_click=logout_handler, color_scheme="red")
                ),
                justify="end",
                spacing="3",
                width="100%",
            ),
            max_width="28rem",
        ),
    )


def _settings_menu(role_label: str, logout_handler: Any) -> rx.Component:
    """Place session identity and logout controls inside the settings popover."""
    return rx.popover.root(
        rx.popover.trigger(
            rx.button(
                rx.icon("settings", size=18),
                aria_label="Open settings",
                title="Settings",
                variant="soft",
                size="2",
            )
        ),
        rx.popover.content(
            rx.vstack(
                rx.text("Account", weight="bold", size="3"),
                rx.badge(role_label, color_scheme="indigo", variant="soft"),
                rx.text(AuthState.username, size="2", color="gray"),
                rx.separator(),
                rx.hstack(
                    rx.icon("sun", size=16, color="var(--amber-9)"),
                    rx.switch(
                        checked=rx.color_mode == "dark",
                        on_click=rx.toggle_color_mode,
                        size="2",
                        color_scheme="indigo",
                        aria_label="Switch between light and dark mode",
                    ),
                    rx.icon("moon", size=16, color="var(--indigo-9)"),
                    rx.spacer(),
                    rx.text(
                        rx.cond(rx.color_mode == "dark", "Dark mode", "Light mode"),
                        size="2",
                        color="gray",
                    ),
                    align="center",
                    justify="between",
                    width="100%",
                ),
                _logout_confirmation(logout_handler),
                align="stretch",
                spacing="3",
                width="100%",
            ),
            side="bottom",
            align="end",
            side_offset=8,
            width="16rem",
        ),
    )


def app_header(
    *,
    role: Role,
    active: str,
    logout_handler: Any,
    trailing_action: Any = None,
) -> rx.Component:
    """Render consistent role-specific navigation for authenticated pages."""
    if role == "admin":
        links = (
            ("Dashboard", "/admin", "dashboard"),
            ("Inventory", "/admin/inventory", "inventory"),
            ("Stock history", "/admin/stock-history", "stock-history"),
            ("Suppliers", "/admin/suppliers", "suppliers"),
            ("Orders", "/admin/orders", "orders"),
        )
        role_label = "Admin"
    else:
        links = (
            ("Shop", "/user", "shop"),
            ("My orders", "/user/orders", "orders"),
            ("My account", "/user/account", "account"),
        )
        role_label = "User"

    account_controls = []
    if trailing_action is not None:
        account_controls.append(trailing_action)
    account_controls.append(_settings_menu(role_label, logout_handler))

    return rx.box(
        rx.flex(
            rx.hstack(
                rx.center(
                    rx.text("GF", weight="bold", color="white", size="3"),
                    width="2.5rem",
                    height="2.5rem",
                    border_radius="0.75rem",
                    background_color="var(--accent-9)",
                    flex_shrink="0",
                ),
                rx.vstack(
                    rx.text("GrocerFlow", weight="bold", size="3", class_name="app-brand-name"),
                    rx.text(
                        "GROCERY & ORDER MANAGEMENT",
                        size="1",
                        color="gray",
                        class_name="app-brand-tagline",
                    ),
                    align="start",
                    spacing="0",
                    class_name="app-brand-copy",
                ),
                align="center",
                spacing="3",
                class_name="app-brand",
            ),
            rx.flex(
                *(
                    rx.link(
                        rx.button(
                            label,
                            variant="solid" if key == active else "ghost",
                            size="2",
                            class_name="app-nav-button",
                        ),
                        href=href,
                    )
                    for label, href, key in links
                ),
                wrap="wrap",
                align="center",
                justify="center",
                gap="2",
                class_name="app-nav",
            ),
            rx.hstack(
                *account_controls,
                align="center",
                wrap="wrap",
                spacing="2",
                class_name="app-header-controls",
            ),
            width="100%",
            max_width="84rem",
            margin_x="auto",
            align="center",
            justify="between",
            gap="3",
            flex_direction={"initial": "column", "lg": "row"},
            class_name="app-header-inner",
        ),
        width="100%",
        padding_x={"initial": "1rem", "md": "2rem"},
        padding_y="1rem",
        box_shadow="0 1px 2px rgb(15 23 42 / 4%)",
        class_name="app-header",
    )


def loading_shell(message: str = "Checking access…") -> rx.Component:
    """Show no protected data until the backend has resolved the session."""
    return rx.center(
        rx.vstack(
            rx.spinner(size="3"),
            rx.text(message, color="gray"),
            align="center",
            spacing="3",
        ),
        min_height="100vh",
        width="100%",
        background_color="var(--gray-2)",
        class_name="auth-loading-shell",
    )
