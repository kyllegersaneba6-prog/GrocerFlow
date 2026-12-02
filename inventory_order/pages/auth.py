"""Public login page."""

from __future__ import annotations

import reflex as rx

from inventory_order.components.layout import app_toast_provider
from inventory_order.state.auth import AuthState


def login_page() -> rx.Component:
    return rx.fragment(
        app_toast_provider(),
        rx.center(
            rx.card(
                rx.form(
                    rx.vstack(
                        rx.center(
                            rx.text("GF", weight="bold", color="white", size="4"),
                            width="3rem",
                            height="3rem",
                            border_radius="1rem",
                            background_color="var(--accent-9)",
                        ),
                        rx.vstack(
                            rx.heading("Welcome back", size="6"),
                            rx.text(
                                "Sign in to continue to your inventory and orders.",
                                color="gray",
                                text_align="center",
                            ),
                            align="center",
                            spacing="2",
                            width="100%",
                        ),
                        rx.vstack(
                            rx.el.label(
                                "Username or email",
                                html_for="login-identifier",
                                class_name="form-label",
                            ),
                            rx.input(
                                id="login-identifier",
                                name="identifier",
                                placeholder="Enter your username or email",
                                required=True,
                                aria_label="Username or email",
                                size="3",
                                width="100%",
                            ),
                            align="start",
                            spacing="1",
                            width="100%",
                        ),
                        rx.vstack(
                            rx.el.label(
                                "Password",
                                html_for="login-password",
                                class_name="form-label",
                            ),
                            rx.input(
                                id="login-password",
                                name="password",
                                placeholder="Enter your password",
                                type="password",
                                required=True,
                                aria_label="Password",
                                size="3",
                                width="100%",
                            ),
                            align="start",
                            spacing="1",
                            width="100%",
                        ),
                        rx.button(
                            rx.cond(AuthState.login_pending, "Signing in…", "Sign in"),
                            type="submit",
                            disabled=AuthState.login_pending,
                            width="100%",
                        ),
                        spacing="4",
                        width="100%",
                        align="stretch",
                    ),
                    on_submit=AuthState.login,
                    reset_on_submit=False,
                    width="100%",
                ),
                rx.text(
                    "New to this shop? ",
                    rx.link("Create an account", href="/register"),
                    color="gray",
                    size="2",
                ),
                max_width="28rem",
                width="100%",
                padding="2rem",
                box_shadow="0 12px 36px rgb(15 23 42 / 8%)",
                class_name="auth-card",
            ),
            min_height="100vh",
            width="100%",
            padding="1.25rem",
            class_name="auth-page",
        ),
    )


def register_page() -> rx.Component:
    """Public signup form; role and permissions are intentionally absent."""
    return rx.center(
        app_toast_provider(),
        rx.card(
            rx.form(
                rx.vstack(
                    rx.center(
                        rx.text("GF", weight="bold", color="white", size="4"),
                        width="3rem",
                        height="3rem",
                        border_radius="1rem",
                        background_color="var(--accent-9)",
                    ),
                    rx.vstack(
                        rx.heading("Create your account", size="6"),
                        rx.text(
                            "Register to browse products and place orders.",
                            color="gray",
                            text_align="center",
                        ),
                        align="center",
                        spacing="2",
                        width="100%",
                    ),
                    rx.vstack(
                        rx.el.label(
                            "Username",
                            html_for="register-username",
                            class_name="form-label",
                        ),
                        rx.input(
                            id="register-username",
                            name="username",
                            placeholder="Choose a username",
                            required=True,
                            min_length=3,
                            max_length=64,
                            aria_label="Username",
                            size="3",
                            width="100%",
                        ),
                        align="start",
                        spacing="1",
                        width="100%",
                    ),
                    rx.vstack(
                        rx.el.label(
                            "Email (optional)",
                            html_for="register-email",
                            class_name="form-label",
                        ),
                        rx.input(
                            id="register-email",
                            name="email",
                            placeholder="you@example.com",
                            type="email",
                            max_length=255,
                            aria_label="Email (optional)",
                            size="3",
                            width="100%",
                        ),
                        align="start",
                        spacing="1",
                        width="100%",
                    ),
                    rx.vstack(
                        rx.el.label(
                            "Password",
                            html_for="register-password",
                            class_name="form-label",
                        ),
                        rx.input(
                            id="register-password",
                            name="password",
                            placeholder="At least 12 characters",
                            type="password",
                            required=True,
                            min_length=12,
                            max_length=256,
                            aria_label="Password",
                            size="3",
                            width="100%",
                        ),
                        align="start",
                        spacing="1",
                        width="100%",
                    ),
                    rx.vstack(
                        rx.el.label(
                            "Confirm password",
                            html_for="register-confirm-password",
                            class_name="form-label",
                        ),
                        rx.input(
                            id="register-confirm-password",
                            name="confirm_password",
                            placeholder="Enter the password again",
                            type="password",
                            required=True,
                            min_length=12,
                            max_length=256,
                            aria_label="Confirm password",
                            size="3",
                            width="100%",
                        ),
                        align="start",
                        spacing="1",
                        width="100%",
                    ),
                    rx.cond(
                        AuthState.auth_message != "",
                        rx.text(
                            AuthState.auth_message,
                            role="alert",
                            color=rx.cond(
                                AuthState.auth_message_kind == "success", "green", "red"
                            ),
                        ),
                        rx.fragment(),
                    ),
                    rx.button(
                        rx.cond(
                            AuthState.register_pending,
                            "Creating account…",
                            "Create account",
                        ),
                        type="submit",
                        disabled=AuthState.register_pending,
                        width="100%",
                    ),
                    rx.text(
                        "Already registered? ",
                        rx.link("Sign in", href="/login"),
                        color="gray",
                        size="2",
                    ),
                    spacing="4",
                    width="100%",
                    align="stretch",
                ),
                on_submit=AuthState.register,
                reset_on_submit=False,
                width="100%",
            ),
            max_width="28rem",
            width="100%",
            padding="2rem",
            box_shadow="0 12px 36px rgb(15 23 42 / 8%)",
            class_name="auth-card",
        ),
        min_height="100vh",
        width="100%",
        padding="1.25rem",
        class_name="auth-page",
    )
