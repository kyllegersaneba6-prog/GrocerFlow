"""Server-authorized User order history state."""

from __future__ import annotations

import asyncio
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
    InvalidOrderStatusError,
    OrderCancellationError,
    OrderNotCancellableError,
    OrderNotFoundError,
    cancel_order as cancel_order_service,
    list_user_orders,
    mark_order_received as mark_order_received_service,
)
from inventory_order.services.order_returns import (
    ReturnRequestError,
    create_return_refund_request,
    list_user_return_requests,
)
from inventory_order.state.auth import AuthState
from inventory_order.state.order_status_views import (
    OrderStatusHistoryView,
    to_status_history_views,
)
from inventory_order.state.sync import OrderInventorySyncState


@dataclass(frozen=True, slots=True)
class OrderHistoryView:
    order_id: int
    order_number: str
    status: str
    total_display: str
    created_at_display: str
    items_summary: str
    status_history: list[OrderStatusHistoryView]
    return_request_status: str = ""
    return_request_reason: str = ""
    return_request_admin_note: str = ""
    return_request_requested_at: str = ""
    return_request_reviewed_by: str = ""


class UserOrdersState(AuthState):
    """Only loads order rows for the principal resolved from this client token."""

    orders: list[OrderHistoryView] = []
    is_loading_orders: bool = False
    order_action_pending: bool = False
    orders_error: str = ""
    orders_owner_username: str = ""
    print_order_id: int | None = None
    selected_order_id: int | None = None
    order_filter: str = "in_progress"
    return_request_order_id: int | None = None
    return_request_order_number: str = ""
    return_request_reason: str = ""
    return_action_pending: bool = False

    @rx.var
    def filtered_orders(self) -> list[OrderHistoryView]:
        """Filter this user's already-authorized order projection for the page tabs."""
        if self.order_filter == "completed":
            return [
                order
                for order in self.orders
                if order.status == "completed"
                and order.return_request_status != "approved"
            ]
        if self.order_filter == "return_refund":
            return [
                order
                for order in self.orders
                if order.status == "completed"
                and order.return_request_status == "approved"
            ]
        if self.order_filter == "cancelled":
            return [order for order in self.orders if order.status == "cancelled"]
        if self.order_filter == "rejected":
            return [order for order in self.orders if order.status == "rejected"]
        return [
            order
            for order in self.orders
            if order.status in {"pending", "processing"}
        ]

    @rx.var
    def order_filter_empty_message(self) -> str:
        """Explain why the currently selected order-history section is empty."""
        if self.order_filter == "completed":
            return "Orders stay here until a return/refund request is approved."
        if self.order_filter == "return_refund":
            return "Approved return/refund requests appear here."
        if self.order_filter == "cancelled":
            return "No cancelled orders."
        if self.order_filter == "rejected":
            return "No rejected orders."
        if not self.orders:
            return "Orders you place will appear here."
        return "No orders are currently in progress."

    def set_order_filter(self, category: str) -> None:
        """Select a supported order-history section."""
        if category in {
            "in_progress",
            "completed",
            "return_refund",
            "cancelled",
            "rejected",
        }:
            self.order_filter = category
            self.selected_order_id = None

    def open_order_details(self, order_id: int) -> None:
        """Open the selected order's details from the compact list."""
        if isinstance(order_id, bool) or not isinstance(order_id, int) or order_id < 1:
            return
        if not any(order.order_id == order_id for order in self.filtered_orders):
            return
        self.selected_order_id = order_id

    def set_order_detail_dialog_open(self, is_open: bool) -> None:
        """Clear the selected order when its controlled detail modal closes."""
        if not is_open:
            self.selected_order_id = None

    def set_return_request_reason(self, reason: str) -> None:
        """Keep the User's draft within the server-validated request limit."""
        self.return_request_reason = reason[:1000] if isinstance(reason, str) else ""

    def open_return_request_form(self, order_id: int) -> None:
        """Open the form only for a completed order in this User's current view."""
        if isinstance(order_id, bool) or not isinstance(order_id, int) or order_id < 1:
            return
        order = next((item for item in self.orders if item.order_id == order_id), None)
        if order is None or order.status != "completed" or order.return_request_status:
            return
        self.selected_order_id = None
        self.return_request_order_id = order_id
        self.return_request_order_number = order.order_number
        self.return_request_reason = ""

    def close_return_request_form(self) -> None:
        """Close the inline request form without submitting it."""
        if self.return_action_pending:
            return
        self.return_request_order_id = None
        self.return_request_order_number = ""
        self.return_request_reason = ""

    async def submit_return_request(self) -> EventSpec | None:
        """Persist an owned completed-order request and notify Admin order views."""
        order_id = self.return_request_order_id
        if isinstance(order_id, bool) or not isinstance(order_id, int) or order_id < 1:
            return rx.toast.error("Choose an eligible completed order first.")
        if self.return_action_pending:
            return rx.toast.warning("Your return/refund request is already being submitted.")

        self.return_action_pending = True
        try:
            async with SessionFactory.begin() as session:
                principal = await require_role(
                    session,
                    client_token=self.router.session.client_token,
                    role="user",
                )
                await create_return_refund_request(
                    session,
                    order_id=order_id,
                    owner_user_id=principal.user_id,
                    reason=self.return_request_reason,
                )
        except (AuthenticationRequired, AuthorizationDenied):
            self.orders = []
            self.orders_owner_username = ""
            self.auth_status = "anonymous"
            self.username = ""
            return rx.redirect("/login")
        except ReturnRequestError as exc:
            return rx.toast.error(str(exc))
        except SQLAlchemyError:
            return rx.toast.error(
                "The return/refund request could not be saved. Please try again."
            )
        finally:
            self.return_action_pending = False

        submitted_reason = self.return_request_reason.strip()
        self.orders = [
            replace(
                order,
                return_request_status="pending",
                return_request_reason=submitted_reason,
                return_request_admin_note="",
                return_request_requested_at="Just now",
                return_request_reviewed_by="",
            )
            if order.order_id == order_id
            else order
            for order in self.orders
        ]
        self.return_request_order_id = None
        self.return_request_order_number = ""
        self.return_request_reason = ""
        self.order_filter = "completed"
        self.selected_order_id = None

        try:
            shared_state = await self.get_state(OrderInventorySyncState)
            published = await shared_state._publish_user_order_change(order_id=order_id)
        except Exception:
            published = False
        if not published:
            return rx.toast.warning(
                "Request saved. It stays under Completed until approved. "
                "Admin live updates failed."
            )
        return rx.toast.success(
            "Request submitted. It will move to Return/Refund after Admin approval. "
            "No payment or stock change was processed."
        )

    async def load_orders(self) -> EventSpec | None:
        self.orders = []
        self.orders_owner_username = ""
        self.print_order_id = None
        self.selected_order_id = None
        self.return_request_order_id = None
        self.return_request_order_number = ""
        self.return_request_reason = ""
        try:
            principal, redirect_to = await self._require_current_role("user")
        except SQLAlchemyError:
            self.orders = []
            self.auth_status = "anonymous"
            self.username = ""
            self.pending_navigation = ""
            return rx.redirect("/login")
        if principal is None:
            self.orders = []
            self.orders_owner_username = ""
            self.auth_status = "anonymous" if redirect_to == "/login" else self.auth_status
            self.pending_navigation = ""
            return rx.redirect(redirect_to or "/login")

        try:
            await asyncio.wait_for(
                self._link_user_notification_feed(),
                timeout=0.25,
            )
        except (TimeoutError, Exception):
            # The notification feed is optional; order history loads from SQLite.
            pass

        self.is_loading_orders = True
        self.orders_error = ""
        try:
            async with SessionFactory() as session:
                records = await list_user_orders(session, user_id=principal.user_id)
                return_requests = await list_user_return_requests(
                    session,
                    user_id=principal.user_id,
                )
            requests_by_order = {
                request.order_id: request for request in return_requests
            }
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
                    status_history=to_status_history_views(order.status_history),
                    return_request_status=(
                        requests_by_order[order.order_id].status
                        if order.order_id in requests_by_order
                        else ""
                    ),
                    return_request_reason=(
                        requests_by_order[order.order_id].reason
                        if order.order_id in requests_by_order
                        else ""
                    ),
                    return_request_admin_note=(
                        requests_by_order[order.order_id].admin_note
                        if order.order_id in requests_by_order
                        else ""
                    ),
                    return_request_requested_at=(
                        requests_by_order[order.order_id].requested_at.strftime(
                            "%b %d, %Y %I:%M %p UTC"
                        )
                        if order.order_id in requests_by_order
                        else ""
                    ),
                    return_request_reviewed_by=(
                        requests_by_order[order.order_id].reviewed_by_username
                        if order.order_id in requests_by_order
                        else ""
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
            self.pending_navigation = ""
        return None

    async def refresh_orders(self) -> EventSpec | None:
        """Refresh order status and saved line details from the local database."""
        return await self.load_orders()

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

    async def confirm_order_received(self, order_id: int) -> EventSpec | None:
        """Let the authenticated order owner complete an accepted order."""
        if isinstance(order_id, bool) or not isinstance(order_id, int) or order_id < 1:
            return rx.toast.error("That order could not be marked received.")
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
                order, newly_completed = await mark_order_received_service(
                    session,
                    order_id=order_id,
                    owner_user_id=principal.user_id,
                    actor_user_id=principal.user_id,
                    actor_username=principal.username,
                    actor_role=principal.role,
                )
                order_number = order.order_number
                completed_at = order.updated_at
        except (AuthenticationRequired, AuthorizationDenied):
            self.orders = []
            self.orders_owner_username = ""
            self.auth_status = "anonymous"
            self.username = ""
            return rx.redirect("/login")
        except (InvalidOrderStatusError, OrderNotFoundError) as exc:
            return rx.toast.error(str(exc))
        except SQLAlchemyError:
            return rx.toast.error(
                "Order receipt could not be saved. Please try again."
            )
        finally:
            self.order_action_pending = False

        completed_event = OrderStatusHistoryView(
            status_label="Completed",
            changed_at_display=completed_at.strftime("%b %d, %Y %I:%M:%S %p UTC"),
            changed_by_display=f"{principal.username} (User)",
        )
        self.orders = [
            replace(
                order_view,
                status="completed",
                status_history=(
                    [*order_view.status_history, completed_event]
                    if newly_completed
                    else order_view.status_history
                ),
            )
            if order_view.order_id == order_id
            else order_view
            for order_view in self.orders
        ]
        self.order_filter = "completed"
        self.selected_order_id = None

        try:
            shared_state = await self.get_state(OrderInventorySyncState)
            published = await shared_state._publish_user_order_change(order_id=order_id)
        except Exception:
            published = False
        if not published:
            return rx.toast.warning(
                f"{order_number} is completed and now appears under Completed. "
                "The Admin live view may need a refresh."
            )
        return rx.toast.success(
            f"{order_number} marked received. It is now under Completed."
        )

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
        self.order_filter = "cancelled"
        self.selected_order_id = None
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
        self.selected_order_id = None
        self.order_action_pending = False
        self.order_filter = "in_progress"
        self.return_request_order_id = None
        self.return_request_order_number = ""
        self.return_request_reason = ""
        self.return_action_pending = False
        return await self._logout()
