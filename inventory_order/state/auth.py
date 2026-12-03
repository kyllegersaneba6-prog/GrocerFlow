"""Authentication state and route guards for Reflex events."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any

import reflex as rx
from reflex.event import EventSpec
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from inventory_order.db import SessionFactory
from inventory_order.services.accounts import AccountValidationError, DuplicateAccountError
from inventory_order.services.account_settings import (
    CurrentPasswordIncorrect,
    PasswordConfirmationMismatch,
    PasswordReuseError,
    change_user_password,
    get_user_account_settings,
    update_user_profile,
)
from inventory_order.services.notifications import (
    list_current_notifications,
    mark_current_notification_read,
)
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
from inventory_order.state.sync import OrderInventorySyncState


logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class NotificationView:
    """Safe notification details for the signed-in recipient's header menu."""

    notification_id: int
    kind: str
    title: str
    message: str
    created_at_display: str
    is_read: bool
    href: str


@dataclass(frozen=True, slots=True)
class NotificationProjection:
    """Private recent notification list with an unread badge count."""

    notifications: list[NotificationView]
    unread_count: int
    error: str = ""


def _home_for_role(role: str) -> str:
    return "/admin" if role == "admin" else "/user"


LOGIN_LOCKOUT_MESSAGE = (
    "Too many sign-in attempts. Please wait 1 minute before trying again."
)


class AuthState(rx.State):
    """Public auth presentation state; database sessions remain authoritative."""

    auth_status: str = "checking"
    username: str = ""
    auth_message: str = ""
    auth_message_kind: str = "error"
    login_pending: bool = False
    register_pending: bool = False
    pending_navigation: str = ""
    notifications_revision: int = 0

    # Underscored state vars are backend-only in Reflex and cannot be changed by
    # browser event arguments. This throttle is per Reflex client session.
    _login_failures: int = 0
    _blocked_until_epoch: float = 0.0

    def begin_user_navigation(self, destination: str) -> None:
        """Show immediate feedback while a User page is opening."""
        if destination in {"shop", "orders", "account"}:
            self.pending_navigation = destination

    def begin_admin_navigation(self, destination: str) -> None:
        """Show immediate feedback while an Admin page is opening."""
        if destination in {"dashboard", "inventory", "stock-history", "orders"}:
            self.pending_navigation = destination

    async def _link_user_notification_feed(self) -> bool:
        """Join the notification invalidation feed after its server-side role check."""
        try:
            shared_state = await self.get_state(OrderInventorySyncState)
            return await shared_state._link_user_client()
        except Exception:
            return False

    @rx.var
    async def notification_projection(self) -> NotificationProjection:
        """Requery private notification rows whenever a committed change is published."""
        try:
            shared_state = await self.get_state(OrderInventorySyncState)
            _shared_revision = shared_state.revision
            _local_revision = self.notifications_revision
            async with SessionFactory.begin() as session:
                _principal, rows = await list_current_notifications(
                    session,
                    client_token=self.router.session.client_token,
                )
            items = [
                NotificationView(
                    notification_id=row.id,
                    kind=row.kind,
                    title=row.title,
                    message=row.message,
                    created_at_display=row.created_at.strftime(
                        "%b %d, %Y %I:%M %p UTC"
                    ),
                    is_read=row.read_at is not None,
                    href=(
                        "/admin/inventory"
                        if row.kind == "admin_low_stock"
                        else "/admin/orders"
                        if row.kind == "admin_new_order"
                        else "/user/orders"
                    ),
                )
                for row in rows
            ]
            return NotificationProjection(
                notifications=items,
                unread_count=sum(not item.is_read for item in items),
            )
        except AuthenticationRequired:
            return NotificationProjection(notifications=[], unread_count=0)
        except SQLAlchemyError:
            return NotificationProjection(
                notifications=[],
                unread_count=0,
                error="Notifications could not be loaded.",
            )

    async def mark_notification_read(self, notification_id: int) -> EventSpec | None:
        """Mark only a notification owned by the current authenticated account."""
        try:
            async with SessionFactory.begin() as session:
                updated = await mark_current_notification_read(
                    session,
                    client_token=self.router.session.client_token,
                    notification_id=notification_id,
                )
        except AuthenticationRequired:
            self.auth_status = "anonymous"
            self.username = ""
            return rx.redirect("/login")
        except SQLAlchemyError:
            return rx.toast.error("Notification could not be updated. Please retry.")
        if not updated:
            return rx.toast.warning("That notification is unavailable.")
        self.notifications_revision += 1
        return None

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
            return rx.toast.error(LOGIN_LOCKOUT_MESSAGE)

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
            self.login_pending = False
            return rx.toast.error("Username/email or password is incorrect.")
        except (SQLAlchemyError, ValueError):
            self.login_pending = False
            return rx.toast.error("Sign-in could not be completed. Please try again.")

        self._login_failures = 0
        self._blocked_until_epoch = 0.0
        self.login_pending = False
        self.pending_navigation = ""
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
        except SQLAlchemyError as exc:
            database_error = getattr(exc, "orig", None)
            logger.error(
                "Public account registration database failure (%s): %s",
                type(database_error or exc).__name__,
                str(database_error or "database operation failed"),
            )
            return rx.toast.error(
                "Registration could not be completed. Please try again."
            )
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
        self.pending_navigation = ""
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
    profile_username: str = ""
    profile_email: str = ""
    profile_confirm_open: bool = False
    profile_current_password: str = ""
    account_loading: bool = False
    account_load_error: str = ""
    profile_saving: bool = False
    password_saving: bool = False

    def set_profile_username(self, value: str) -> None:
        self.profile_username = value

    def set_profile_email(self, value: str) -> None:
        self.profile_email = value

    def set_profile_current_password(self, value: str) -> None:
        self.profile_current_password = value

    def set_profile_confirm_open(self, is_open: bool) -> None:
        self.profile_confirm_open = is_open
        if not is_open:
            self.profile_current_password = ""

    async def begin_profile_save(
        self,
        form_data: dict[str, Any],
    ) -> EventSpec | None:
        """Open password confirmation before saving account details."""
        username = form_data.get("username", "")
        email = form_data.get("email", "")
        if not isinstance(username, str) or not isinstance(email, str):
            return rx.toast.error("Enter valid account details and try again.")

        principal, redirect_to = await self._require_current_role("user")
        if principal is None:
            return rx.redirect(redirect_to or "/login")

        self.profile_username = username
        self.profile_email = email
        self.profile_current_password = ""
        self.profile_confirm_open = True
        return None

    async def load_user_home(self) -> EventSpec | None:
        self.account_loading = True
        self.account_load_error = ""
        try:
            principal, redirect_to = await self._require_current_role("user")
            if principal is None:
                self.view_message = ""
                return rx.redirect(redirect_to or "/login")
            async with SessionFactory.begin() as session:
                settings = await get_user_account_settings(
                    session,
                    client_token=self.router.session.client_token,
                )
            self.profile_username = settings.username
            self.profile_email = settings.email or ""
            self.view_message = "User access authorized."
            return None
        except (AuthenticationRequired, AuthorizationDenied):
            principal, redirect_to = await self._require_current_role("user")
            if principal is None:
                return rx.redirect(redirect_to or "/login")
            self.account_load_error = "Account settings could not be loaded. Please retry."
            return rx.toast.error(self.account_load_error)
        except SQLAlchemyError:
            self.account_load_error = "Account settings could not be loaded. Please retry."
            return rx.toast.error(self.account_load_error)
        finally:
            self.account_loading = False
            self.pending_navigation = ""

    async def save_profile(self, form_data: dict[str, Any]) -> EventSpec | None:
        """Persist editable profile fields after server-side role/password checks."""
        if self.profile_saving:
            return rx.toast.warning("Your profile is already being saved.")
        current_password = form_data.get("current_password", "")
        username = self.profile_username
        email = self.profile_email
        if not all(isinstance(value, str) for value in (username, email, current_password)):
            return rx.toast.error("Enter valid account details and try again.")

        principal, redirect_to = await self._require_current_role("user")
        if principal is None:
            return rx.redirect(redirect_to or "/login")
        self.profile_saving = True
        try:
            async with SessionFactory.begin() as session:
                settings = await update_user_profile(
                    session,
                    client_token=self.router.session.client_token,
                    current_password=current_password,
                    username=username,
                    email=email or None,
                )
        except CurrentPasswordIncorrect as exc:
            return rx.toast.error(str(exc))
        except DuplicateAccountError as exc:
            return rx.toast.error(str(exc))
        except AccountValidationError as exc:
            return rx.toast.error(str(exc))
        except IntegrityError:
            return rx.toast.error("That username or email is already in use.")
        except (AuthenticationRequired, AuthorizationDenied):
            self.auth_status = "anonymous"
            self.username = ""
            return rx.redirect("/login")
        except SQLAlchemyError:
            return rx.toast.error("Profile changes could not be saved. Please try again.")
        finally:
            self.profile_saving = False
            self.profile_current_password = ""

        self.profile_username = settings.username
        self.profile_email = settings.email or ""
        self.username = settings.username
        self.profile_confirm_open = False
        return rx.toast.success("Account details updated.")

    async def change_password(self, form_data: dict[str, Any]) -> EventSpec | None:
        """Change the password while retaining this session and revoking others."""
        if self.password_saving:
            return rx.toast.warning("A password change is already being processed.")
        current_password = form_data.get("current_password", "")
        new_password = form_data.get("new_password", "")
        confirmation = form_data.get("confirm_password", "")
        if not all(
            isinstance(value, str)
            for value in (current_password, new_password, confirmation)
        ):
            return rx.toast.error("Enter valid password details and try again.")

        principal, redirect_to = await self._require_current_role("user")
        if principal is None:
            return rx.redirect(redirect_to or "/login")
        self.password_saving = True
        try:
            async with SessionFactory.begin() as session:
                await change_user_password(
                    session,
                    client_token=self.router.session.client_token,
                    current_password=current_password,
                    new_password=new_password,
                    confirmation=confirmation,
                )
        except CurrentPasswordIncorrect as exc:
            return rx.toast.error(str(exc))
        except PasswordConfirmationMismatch as exc:
            return rx.toast.error(str(exc))
        except PasswordReuseError as exc:
            return rx.toast.error(str(exc))
        except AccountValidationError as exc:
            return rx.toast.error(str(exc))
        except (AuthenticationRequired, AuthorizationDenied):
            self.auth_status = "anonymous"
            self.username = ""
            return rx.redirect("/login")
        except SQLAlchemyError:
            return rx.toast.error("Password could not be changed. Please try again.")
        finally:
            self.password_saving = False

        return rx.toast.success("Password changed. Other signed-in sessions were logged out.")
