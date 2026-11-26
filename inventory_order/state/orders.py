"""Server-authorized User order history state."""

from __future__ import annotations

from dataclasses import dataclass, replace

import reflex as rx
from reflex.event import EventSpec
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy import select

from inventory_order.db import SessionFactory
from inventory_order.models import Order
from inventory_order.services.authentication import (
    AuthenticationRequired,
    AuthorizationDenied,
    require_role,
)
from inventory_order.services.catalog import format_price
from inventory_order.services.orders import (
    OrderCancellationError,
    OrderNotCancellableError,
    OrderNotFoundError,
    cancel_order as cancel_order_service,
    list_user_orders,
)
from inventory_order.state.auth import AuthState
from inventory_order.state.sync import OrderInventorySyncState


@dataclass(frozen=True, slots=True)
class OrderHistoryView:
    order_id: int
    order_number: str
    status: str
    total_display: str
    created_at_display: str
    items_summary: str


class UserOrdersState(AuthState):
    """Only loads order rows for the principal resolved from this client token."""

    orders: list[OrderHistoryView] = []
    is_loading_orders: bool = False
    order_action_pending: bool = False
    orders_error: str = ""
    orders_owner_username: str = ""
    print_order_id: int | None = None

    async def load_orders(self) -> EventSpec | None:
        self.orders = []
        self.orders_owner_username = ""
        self.print_order_id = None
        try:
            principal, redirect_to = await self._require_current_role("user")
        except SQLAlchemyError:
            self.orders = []
            self.auth_status = "anonymous"
            self.username = ""
            return rx.redirect("/login")
        if principal is None:
            self.orders = []
            self.orders_owner_username = ""
            self.auth_status = "anonymous" if redirect_to == "/login" else self.auth_status
            return rx.redirect(redirect_to or "/login")

        self.is_loading_orders = True
        self.orders_error = ""
        try:
            async with SessionFactory() as session:
                records = await list_user_orders(session, user_id=principal.user_id)
            self.orders = [
                OrderHistoryView(
                    order_id=order.order_id,
                    order_number=order.order_number,
                    status=order.status,
                    total_display=format_price(order.total_centavos),
                    created_at_display=order.created_at.strftime("%b %d, %Y %I:%M %p UTC"),
                    items_summary="\n".join(
                        f"{item.quantity} × {item.name} (SKU {item.sku}) · "
                        f"{format_price(item.unit_price_centavos)} each = "
                        f"{format_price(item.line_total_centavos)}"
                        for item in order.items
                    ),
                )
                for order in records
            ]
            self.orders_owner_username = principal.username
        except SQLAlchemyError:
            self.orders = []
            self.orders_owner_username = ""
            self.orders_error = "Order history could not be loaded. Please try again."
            return rx.toast.error(self.orders_error)
        finally:
            self.is_loading_orders = False
        return None

    async def print_receipt(self, order_id: int) -> EventSpec | None:
        """Print one receipt only after confirming the persisted User owns it."""
        if isinstance(order_id, bool) or not isinstance(order_id, int) or order_id < 1:
            return rx.toast.error("That receipt is unavailable.")
        try:
            async with SessionFactory.begin() as session:
                principal = await require_role(
                    session,
                    client_token=self.router.session.client_token,
                    role="user",
                )
                owned_order_id = await session.scalar(
                    select(Order.id).where(
                        Order.id == order_id,
                        Order.user_id == principal.user_id,
                    )
                )
        except (AuthenticationRequired, AuthorizationDenied):
            self.orders = []
            self.orders_owner_username = ""
            self.auth_status = "anonymous"
            self.username = ""
            return rx.redirect("/login")
        except SQLAlchemyError:
            self.orders = []
            self.orders_owner_username = ""
            self.auth_status = "anonymous"
            self.username = ""
            return rx.redirect("/login")

        if owned_order_id is None:
            return rx.toast.error("That receipt is unavailable.")
        self.print_order_id = order_id
        return rx.call_script("setTimeout(() => window.print(), 150)")

    async def cancel_pending_order(self, order_id: int) -> EventSpec | None:
        """Cancel only this User's pending order and restore stock atomically."""
        if isinstance(order_id, bool) or not isinstance(order_id, int) or order_id < 1:
            return rx.toast.error("That order could not be cancelled.")
        if self.order_action_pending:
            return rx.toast.warning("An order action is already being processed.")

        self.order_action_pending = True
        try:
            async with SessionFactory.begin() as session:
                principal = await require_role(
                    session,
                    client_token=self.router.session.client_token,
                    role="user",
                )
                order = await cancel_order_service(
                    session,
                    order_id=order_id,
                    actor_user_id=principal.user_id,
                    actor_username=principal.username,
                    actor_role=principal.role,
                    owner_user_id=principal.user_id,
                )
                order_number = order.order_number
        except (AuthenticationRequired, AuthorizationDenied):
            self.orders = []
            self.orders_owner_username = ""
            self.auth_status = "anonymous"
            self.username = ""
            return rx.redirect("/login")
        except (OrderCancellationError, OrderNotCancellableError, OrderNotFoundError) as exc:
            return rx.toast.error(str(exc))
        except SQLAlchemyError:
            return rx.toast.error(
                "Order cancellation could not be completed. No stock changes were saved."
            )
        finally:
            self.order_action_pending = False

        self.orders = [
            replace(order, status="cancelled") if order.order_id == order_id else order
            for order in self.orders
        ]
        try:
            shared_state = await self.get_state(OrderInventorySyncState)
            published = await shared_state._publish_user_order_change(order_id=order_id)
        except Exception:
            published = False
        if not published:
            return rx.toast.warning(
                f"{order_number} was cancelled and stock was returned. Admin live updates failed; refresh the Admin page."
            )
        return rx.toast.success(f"{order_number} cancelled. Its stock was returned to inventory.")

    async def logout(self) -> EventSpec:
        """Clear private order projections before revoking the User session."""
        self.orders = []
        self.orders_owner_username = ""
        self.print_order_id = None
        self.order_action_pending = False
        return await self._logout()
