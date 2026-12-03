"""Shared page navigation and neutral loading presentation."""

from __future__ import annotations

from typing import Any, Literal

import reflex as rx
from reflex_components_sonner.toast import ToastProps

from inventory_order.state.auth import AuthState, NotificationView

Role = Literal["admin", "user"]


def app_toast_provider() -> rx.Component:
    """Use a short, consistent lifetime for app action notifications."""
    return rx.toast.provider(
        close_button=False,
        toast_options=ToastProps(duration=5000, close_button=False),
    )


def app_logo(
    *,
    size: str,
    alt: str = "GrocerFlow logo",
) -> rx.Component:
    """Render the same SVG mark used by the browser favicon."""
    return rx.image(
        src="/favicon.svg",
        alt=alt,
        width=size,
        height=size,
        object_fit="contain",
        flex_shrink="0",
        class_name="app-brand-logo",
    )


def user_nav_button(
    label: str,
    href: str,
    destination: str,
    *,
    variant: str = "solid",
    size: str = "2",
    width: str | None = None,
    class_name: str | None = None,
) -> rx.Component:
    """Track a User route change so its page can show a centered loader."""
    button_props: dict[str, Any] = {
        "variant": variant,
        "size": size,
    }
    if width is not None:
        button_props["width"] = width
    if class_name is not None:
        button_props["class_name"] = class_name

    return rx.button(
        label,
        on_click=[
            AuthState.begin_user_navigation(destination),
            rx.redirect(href),
        ],
        disabled=AuthState.pending_navigation != "",
        **button_props,
    )


def admin_nav_button(
    label: str,
    href: str,
    destination: str,
    *,
    variant: str = "solid",
    size: str = "2",
    class_name: str | None = None,
) -> rx.Component:
    """Show the same immediate route-loading feedback on Admin navigation."""
    return rx.button(
        label,
        on_click=[
            AuthState.begin_admin_navigation(destination),
            rx.redirect(href),
        ],
        disabled=AuthState.pending_navigation != "",
        variant=variant,
        size=size,
        class_name=class_name,
    )


def _notification_item(notification: NotificationView) -> rx.Component:
    """Render one private notification with its matching destination and read action."""
    return rx.card(
        rx.vstack(
            rx.hstack(
                rx.link(
                    rx.text(notification.title, weight="bold", size="2"),
                    href=notification.href,
                ),
                rx.spacer(),
                rx.badge(
                    rx.cond(notification.is_read, "Read", "New"),
                    color_scheme=rx.cond(notification.is_read, "gray", "indigo"),
                    variant="soft",
                ),
                width="100%",
                align="center",
            ),
            rx.text(notification.message, size="2", color="gray", width="100%"),
            rx.hstack(
                rx.text(notification.created_at_display, size="1", color="gray"),
                rx.spacer(),
                rx.cond(
                    notification.is_read,
                    rx.fragment(),
                    rx.button(
                        "Mark read",
                        on_click=AuthState.mark_notification_read(
                            notification.notification_id
                        ),
                        variant="ghost",
                        size="1",
                    ),
                ),
                width="100%",
                align="center",
            ),
            align="start",
            spacing="2",
            width="100%",
        ),
        width="100%",
    )


def _notifications_menu() -> rx.Component:
    """Show persisted account notifications and the current unread count."""
    projection = AuthState.notification_projection
    return rx.popover.root(
        rx.popover.trigger(
            rx.button(
                rx.hstack(
                    rx.icon("bell", size=18),
                    rx.badge(
                        projection.unread_count,
                        color_scheme="indigo",
                        variant="solid",
                    ),
                    align="center",
                    spacing="2",
                ),
                aria_label="Notifications",
                title="Notifications",
                variant="soft",
                size="2",
            )
        ),
        rx.popover.content(
            rx.vstack(
                rx.hstack(
                    rx.text("Notifications", weight="bold", size="3"),
                    rx.spacer(),
                    rx.badge(
                        projection.unread_count,
                        " unread",
                        color_scheme="indigo",
                        variant="soft",
                    ),
                    width="100%",
                    align="center",
                ),
                rx.cond(
                    projection.error != "",
                    rx.text(projection.error, size="2", color="red", role="alert"),
                    rx.fragment(),
                ),
                rx.cond(
                    projection.notifications.length() > 0,
                    rx.vstack(
                        rx.foreach(projection.notifications, _notification_item),
                        align="stretch",
                        spacing="2",
                        width="100%",
                        max_height="25rem",
                        overflow_y="auto",
                    ),
                    rx.text("No notifications yet.", size="2", color="gray"),
                ),
                align="start",
                spacing="3",
                width="100%",
            ),
            side="bottom",
            align="end",
            side_offset=8,
            width="min(24rem, calc(100vw - 2rem))",
            class_name="app-popover-content",
        ),
    )


def _nav_item(
    *,
    label: str,
    href: str,
    key: str,
    active: str,
    role: Role,
) -> rx.Component:
    """Render role-specific navigation with immediate loading feedback."""
    if role == "admin":
        return admin_nav_button(
            label,
            href,
            key,
            variant="solid" if key == active else "ghost",
            size="2",
            class_name="app-nav-button",
        )

    return user_nav_button(
        label,
        href,
        key,
        variant="solid" if key == active else "ghost",
        size="2",
        class_name="app-nav-button",
    )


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
            class_name="app-dialog-content",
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
            class_name="app-popover-content",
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
    account_controls.append(_notifications_menu())
    account_controls.append(_settings_menu(role_label, logout_handler))

    return rx.box(
        rx.flex(
            rx.hstack(
                app_logo(size="2.5rem", alt=""),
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
                    _nav_item(
                        label=label,
                        href=href,
                        key=key,
                        active=active,
                        role=role,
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
        class_name="auth-loading-shell app-loading-state",
    )


def content_loading_state(message: str) -> rx.Component:
    """Match the centered User page loader while keeping the shared header visible."""
    return rx.center(
        rx.vstack(
            rx.spinner(size="3"),
            rx.text(message, color="gray"),
            align="center",
            spacing="3",
        ),
        min_height="65vh",
        width="100%",
        class_name="app-loading-state",
    )
