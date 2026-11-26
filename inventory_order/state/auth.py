"""Authentication state and route guards for Reflex events."""

from __future__ import annotations

import time
from typing import Any

import reflex as rx
from reflex.event import EventSpec
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from inventory_order.db import SessionFactory
from inventory_order.services.accounts import AccountValidationError, DuplicateAccountError
from inventory_order.services.authentication import (
    AuthenticationRequired,
    AuthorizationDenied,
    InvalidCredentials,
    Principal,
    authenticate,
    register_user,
    require_role,
    resolve_session,
    revoke_session,
)


def _home_for_role(role: str) -> str:
    return "/admin" if role == "admin" else "/user"


class AuthState(rx.State):
    """Public auth presentation state; database sessions remain authoritative."""

    auth_status: str = "checking"
    username: str = ""
    auth_message: str = ""
    auth_message_kind: str = "error"
    login_pending: bool = False
    register_pending: bool = False

    # Underscored state vars are backend-only in Reflex and cannot be changed by
    # browser event arguments. This throttle is per Reflex client session.
    _login_failures: int = 0
    _blocked_until_epoch: float = 0.0

    async def _require_current_role(
        self,
        role: str,
    ) -> tuple[Principal | None, str | None]:
        """Authorize from the server-provided Reflex token and persisted User role."""
        client_token = self.router.session.client_token
        try:
            async with SessionFactory.begin() as session:
                principal = await require_role(
                    session,
                    client_token=client_token,
                    role=role,
                )
        except AuthorizationDenied:
            async with SessionFactory.begin() as session:
                principal = await resolve_session(
                    session,
                    client_token=client_token,
                )
            if principal is None:
                self.auth_status = "anonymous"
                self.username = ""
                return None, "/login"
            self.auth_status = principal.role
            self.username = principal.username
            return None, _home_for_role(principal.role)
        except AuthenticationRequired:
            self.auth_status = "anonymous"
            self.username = ""
            return None, "/login"

        self.auth_status = principal.role
        self.username = principal.username
        return principal, None

    async def login(self, form_data: dict[str, Any]) -> EventSpec | None:
        """Authenticate credentials; role is always loaded from the database."""
        now = time.time()
        if now < self._blocked_until_epoch:
            self.auth_message = "Too many sign-in attempts. Please wait before trying again."
            return None

        identifier = form_data.get("identifier", "")
        password = form_data.get("password", "")
        self.login_pending = True
        self.auth_message = ""
        self.auth_message_kind = "error"
        try:
            async with SessionFactory.begin() as session:
                principal = await authenticate(
                    session,
                    identifier=identifier,
                    password=password,
                    client_token=self.router.session.client_token,
                )
        except InvalidCredentials:
            self._login_failures += 1
            if self._login_failures >= 5:
                self._blocked_until_epoch = now + 60
                self._login_failures = 0
            self.auth_message = "Username/email or password is incorrect."
            self.login_pending = False
            return None
        except (SQLAlchemyError, ValueError):
            self.auth_message = "Sign-in could not be completed. Please try again."
            self.login_pending = False
            return None

        self._login_failures = 0
        self._blocked_until_epoch = 0.0
        self.login_pending = False
        self.auth_status = principal.role
        self.username = principal.username
        return rx.redirect(_home_for_role(principal.role))

    async def register(self, form_data: dict[str, Any]) -> EventSpec | None:
        """Register a regular User; submitted role or permission fields are ignored."""
        username = form_data.get("username", "")
        email = form_data.get("email", "")
        password = form_data.get("password", "")
        confirmation = form_data.get("confirm_password", "")

        if not all(isinstance(value, str) for value in (username, email, password, confirmation)):
            self.auth_message = "Enter valid account details and try again."
            self.auth_message_kind = "error"
            return None
        if password != confirmation:
            self.auth_message = "The passwords do not match."
            self.auth_message_kind = "error"
            return None

        self.register_pending = True
        self.auth_message = ""
        self.auth_message_kind = "error"
        try:
            async with SessionFactory.begin() as session:
                await register_user(
                    session,
                    username=username,
                    email=email or None,
                    password=password,
                )
        except DuplicateAccountError:
            self.auth_message = "That username or email is unavailable."
            return None
        except IntegrityError:
            # A concurrent signup may win after the service's uniqueness query.
            self.auth_message = "That username or email is unavailable."
            return None
        except AccountValidationError as exc:
            self.auth_message = str(exc)
            return None
        except SQLAlchemyError:
            self.auth_message = "Registration could not be completed. Please try again."
            return None
        finally:
            self.register_pending = False

        self.auth_message = "Account created. Sign in with your new account."
        self.auth_message_kind = "success"
        return rx.redirect("/login")

    async def logout(self) -> EventSpec:
        """Revoke this tab's persisted session and clear its reactive identity."""
        return await self._logout()

    async def _logout(self) -> EventSpec:
        """Backend helper shared by specialized states that hold private view data."""
        async with SessionFactory.begin() as session:
            await revoke_session(
                session,
                client_token=self.router.session.client_token,
            )
        self.auth_status = "anonymous"
        self.username = ""
        self.auth_message = ""
        return rx.redirect("/login")

    async def route_home(self) -> EventSpec | None:
        """Redirect the root route using a fresh server-side session lookup."""
        client_token = self.router.session.client_token
        async with SessionFactory.begin() as session:
            principal = await resolve_session(session, client_token=client_token)
        if principal is None:
            self.auth_status = "anonymous"
            self.username = ""
            return rx.redirect("/login")
        self.auth_status = principal.role
        self.username = principal.username
        return rx.redirect(_home_for_role(principal.role))

    async def redirect_if_authenticated(self) -> EventSpec | None:
        """Keep authenticated accounts on their own role landing page."""
        client_token = self.router.session.client_token
        async with SessionFactory.begin() as session:
            principal = await resolve_session(session, client_token=client_token)
        if principal is None:
            self.auth_status = "anonymous"
            self.username = ""
            return None
        self.auth_status = principal.role
        self.username = principal.username
        return rx.redirect(_home_for_role(principal.role))

    async def guard_admin_route(self) -> EventSpec | None:
        """Protect the Admin landing route before any private UI can render."""
        principal, redirect_to = await self._require_current_role("admin")
        if principal is None:
            return rx.redirect(redirect_to or "/login")
        return None

    async def guard_user_route(self) -> EventSpec | None:
        """Protect the User landing route before any private UI can render."""
        principal, redirect_to = await self._require_current_role("user")
        if principal is None:
            return rx.redirect(redirect_to or "/login")
        return None


class AdminInventoryState(AuthState):
    """Standalone Admin guard retained for the original auth acceptance tests."""

    view_message: str = ""

    async def load_inventory(self) -> EventSpec | None:
        """Check Admin access; the active inventory page uses InventoryState."""
        principal, redirect_to = await self._require_current_role("admin")
        if principal is None:
            self.view_message = ""
            return rx.redirect(redirect_to or "/login")
        self.view_message = "Inventory access authorized."
        return None


class UserHomeState(AuthState):
    """User dashboard route guard for private user-facing views."""

    view_message: str = ""

    async def load_user_home(self) -> EventSpec | None:
        principal, redirect_to = await self._require_current_role("user")
        if principal is None:
            self.view_message = ""
            return rx.redirect(redirect_to or "/login")
        self.view_message = "User access authorized."
        return None
