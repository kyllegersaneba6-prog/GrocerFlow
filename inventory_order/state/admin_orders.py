"""Role-protected Admin order list, details, and status controls."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

import reflex as rx
from reflex.event import EventSpec
from sqlalchemy.exc import SQLAlchemyError

from inventory_order.db import SessionFactory
from inventory_order.services.authentication import (
    AuthenticationRequired,
    AuthorizationDenied,
    require_role,
)
from inventory_order.services.catalog import format_price
from inventory_order.services.order_reports import build_orders_csv
from inventory_order.services.orders import (
    InvalidOrderStatusError,
    OrderCancellationError,
    OrderNotCancellableError,
    OrderNotFoundError,
    cancel_order as cancel_order_service,
    list_admin_orders,
    set_order_status,
)
from inventory_order.state.auth import AuthState
from inventory_order.state.sync import OrderInventorySyncState


@dataclass(frozen=True, slots=True)
class AdminOrderView:
    """Private, render-ready order and customer details for authorized Admins."""

    order_id: int
    order_number: str
    customer_username: str
    customer_email: str
    status: str
    cancelled_by_display: str
    total_display: str
    created_at_display: str
    updated_at_display: str
    items_summary: str


@dataclass(frozen=True, slots=True)
class AdminOrdersProjection:
    """Private computed result; never placed in the shared invalidation state."""

    orders: list[AdminOrderView]
    error: str


def _format_timestamp(value: datetime) -> str:
    return value.strftime("%b %d, %Y %I:%M:%S %p UTC")


class AdminOrdersState(AuthState):
    """Loads fresh authorized order data whenever the shared revision changes."""

    is_loading_orders: bool = False
    orders_ready: bool = False
    orders_error: str = ""
    order_action_pending: bool = False
    is_exporting: bool = False

    @rx.var
    async def order_projection(self) -> AdminOrdersProjection:
        """Requery private order data on a push invalidation from any client."""
        try:
            shared_state = await self.get_state(OrderInventorySyncState)
            # Reading this value makes the cached async computed var depend on
            # the SharedState signal while the returned rows remain private.
            _revision = shared_state.revision
            async with SessionFactory.begin() as session:
                await require_role(
                    session,
                    client_token=self.router.session.client_token,
                    role="admin",
                )
                records = await list_admin_orders(session)
            return AdminOrdersProjection(
                orders=[
                    AdminOrderView(
                        order_id=order.order_id,
                        order_number=order.order_number,
                        customer_username=order.customer_username,
                        customer_email=order.customer_email or "",
                        status=order.status,
                        cancelled_by_display=(
                            f"{order.cancelled_by_username_snapshot} ({order.cancelled_by_role}) · "
                            f"{_format_timestamp(order.cancelled_at)}"
                            if order.is_cancelled
                            and order.cancelled_by_username_snapshot
                            and order.cancelled_by_role
                            and order.cancelled_at
                            else ""
                        ),
                        total_display=format_price(order.total_centavos),
                        created_at_display=_format_timestamp(order.created_at),
                        updated_at_display=_format_timestamp(order.updated_at),
                        items_summary="\n".join(
                            f"{item.quantity} × {item.name} (SKU {item.sku}) · "
                            f"{format_price(item.unit_price_centavos)} each = "
                            f"{format_price(item.line_total_centavos)}"
                            for item in order.items
                        ),
                    )
                    for order in records
                ],
                error="",
            )
        except (AuthenticationRequired, AuthorizationDenied):
            return AdminOrdersProjection(orders=[], error="")
        except SQLAlchemyError:
            return AdminOrdersProjection(
                orders=[],
                error="Orders could not be loaded. Try Refresh in a moment.",
            )

    async def load_orders(self) -> EventSpec | None:
        """Guard the page and link only an authorized Admin browser client."""
        self.is_loading_orders = True
        self.orders_ready = False
        self.orders_error = ""
        try:
            principal, redirect_to = await self._require_current_role("admin")
        except SQLAlchemyError:
            principal, redirect_to = None, "/login"
        if principal is None:
            self.orders_ready = False
            self.is_loading_orders = False
            return rx.redirect(redirect_to or "/login")

        try:
            shared_state = await self.get_state(OrderInventorySyncState)
            linked = await shared_state._link_admin_client()
        except Exception:
            linked = False
        if not linked:
            self.orders_ready = False
            self.is_loading_orders = False
            return rx.redirect("/login")

        self.orders_ready = True
        self.is_loading_orders = False
        return None

    async def refresh_orders(self) -> EventSpec | None:
        """Role-checked manual recovery action; normal updates arrive by push."""
        return await self.load_orders()

    async def export_orders_csv(self) -> EventSpec | None:
        """Create a CSV only after rechecking Admin role in the report query."""
        if self.is_exporting:
            return rx.toast.warning("The order report is already being prepared.")
        self.is_exporting = True
        try:
            async with SessionFactory.begin() as session:
                await require_role(
                    session,
                    client_token=self.router.session.client_token,
                    role="admin",
                )
                records = await list_admin_orders(session)
            csv_data = build_orders_csv(records)
        except (AuthenticationRequired, AuthorizationDenied):
            self.orders_ready = False
            self.auth_status = "anonymous"
            self.username = ""
            return rx.redirect("/login")
        except SQLAlchemyError:
            self.orders_error = "Order report could not be generated. Please try again."
            return rx.toast.error(self.orders_error)
        finally:
            self.is_exporting = False

        self.orders_error = ""
        file_timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        return rx.download(
            data=csv_data,
            filename=f"orders-report-{file_timestamp}-utc.csv",
            mime_type="text/csv;charset=utf-8",
        )

    async def change_order_status(
        self,
        order_id: int,
        status: str,
    ) -> EventSpec | None:
        """Update a persisted order only after rechecking Admin authorization."""
        principal, redirect_to = await self._require_current_role("admin")
        if principal is None:
            self.orders_ready = False
            return rx.redirect(redirect_to or "/login")

        self.order_action_pending = True
        try:
            async with SessionFactory.begin() as session:
                order = await set_order_status(
                    session,
                    order_id=order_id,
                    status=status,
                )
                order_number = order.order_number
        except (InvalidOrderStatusError, OrderNotFoundError) as exc:
            self.orders_error = str(exc)
            self.order_action_pending = False
            return rx.toast.error(self.orders_error)
        except SQLAlchemyError:
            self.orders_error = "Order status could not be saved. Please try again."
            self.order_action_pending = False
            return rx.toast.error(self.orders_error)
        self.order_action_pending = False

        try:
            shared_state = await self.get_state(OrderInventorySyncState)
            if not await shared_state._publish_admin_change():
                self.orders_error = "Status was saved, but the live update signal failed."
                return rx.toast.warning(self.orders_error)
        except Exception:
            self.orders_error = "Status was saved, but the live update signal failed."
            return rx.toast.warning(self.orders_error)

        self.orders_error = ""
        return rx.toast.success(f"{order_number} status updated.")

    async def cancel_pending_order(self, order_id: int) -> EventSpec | None:
        """Cancel a pending order as Admin, restoring stock in the same commit."""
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
                    role="admin",
                )
                order = await cancel_order_service(
                    session,
                    order_id=order_id,
                    actor_user_id=principal.user_id,
                    actor_username=principal.username,
                    actor_role=principal.role,
                )
                order_number = order.order_number
        except (AuthenticationRequired, AuthorizationDenied):
            self.orders_ready = False
            self.auth_status = "anonymous"
            self.username = ""
            return rx.redirect("/login")
        except (OrderCancellationError, OrderNotCancellableError, OrderNotFoundError) as exc:
            self.orders_error = str(exc)
            return rx.toast.error(self.orders_error)
        except SQLAlchemyError:
            self.orders_error = (
                "Order cancellation could not be completed. No stock changes were saved."
            )
            return rx.toast.error(self.orders_error)
        finally:
            self.order_action_pending = False

        try:
            shared_state = await self.get_state(OrderInventorySyncState)
            published = await shared_state._publish_admin_change()
        except Exception:
            published = False
        if not published:
            self.orders_error = (
                f"{order_number} was cancelled and stock was returned, but the live update signal failed."
            )
            return rx.toast.warning(self.orders_error)

        self.orders_error = ""
        return rx.toast.success(f"{order_number} cancelled. Stock was returned to inventory.")

    async def logout(self) -> EventSpec:
        """Clear Admin order-page flags before revoking the persisted session."""
        self.orders_ready = False
        self.orders_error = ""
        self.is_loading_orders = False
        self.order_action_pending = False
        return await self._logout()
