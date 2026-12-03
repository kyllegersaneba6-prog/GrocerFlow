"""Role-protected Admin order list, details, and status controls."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, replace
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
    count_admin_orders,
    list_admin_orders,
    list_admin_orders_page,
    set_order_status,
)
from inventory_order.services.order_returns import (
    InvalidReturnReceiptError,
    ReturnRequestError,
    ReturnReceiptNotAllowedError,
    list_admin_return_requests,
    review_return_refund_request,
)
from inventory_order.services.return_receiving import (
    ReturnReceiptHistoryEntry,
    ReturnReceiptLineInput,
    ReturnReceivableItemEntry,
    get_return_receipt_draft,
    get_return_receipt_summaries,
    record_return_receipt,
)
from inventory_order.state.auth import AuthState
from inventory_order.state.order_status_views import (
    OrderStatusHistoryView,
    to_status_history_views,
)
from inventory_order.state.sync import OrderInventorySyncState


ADMIN_ORDER_PAGE_SIZE = 20
logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class AdminOrderView:
    """Private, render-ready order and customer details for authorized Admins."""

    order_id: int
    order_number: str
    customer_username: str
    customer_email: str
    status: str
    return_status: str
    is_rejected: bool
    cancelled_by_display: str
    total_display: str
    created_at_display: str
    updated_at_display: str
    items_summary: str
    status_history: list[OrderStatusHistoryView]


@dataclass(frozen=True, slots=True)
class AdminReturnRequestView:
    """Return/refund request details restricted to authorized Admin sessions."""

    request_id: int
    order_id: int
    order_number: str
    customer_username: str
    customer_email: str
    status: str
    reason: str
    admin_note: str
    requested_at_display: str
    reviewed_at_display: str
    reviewed_by_username: str
    received_quantity: int
    expected_quantity: int
    return_complete: bool
    receipt_history: list["AdminReturnReceiptHistoryView"]


@dataclass(frozen=True, slots=True)
class AdminReturnReceiptHistoryView:
    receipt_id: int
    received_at_display: str
    received_by_username: str
    items_summary: str


@dataclass(frozen=True, slots=True)
class AdminReturnReceiptItemView:
    order_item_id: int
    sku: str
    name: str
    ordered_quantity: int
    previously_received: int
    remaining_quantity: int
    received_now: str = "0"
    restock_now: str = "0"


@dataclass(frozen=True, slots=True)
class AdminOrdersProjection:
    """Private computed result; never placed in the shared invalidation state."""

    orders: list[AdminOrderView]
    return_requests: list[AdminReturnRequestView]
    error: str
    total_count: int = 0
    page_count: int = 1
    current_page: int = 1


def _format_timestamp(value: datetime) -> str:
    return value.strftime("%b %d, %Y %I:%M:%S %p UTC")


class AdminOrdersState(AuthState):
    """Loads fresh authorized order data whenever the shared revision changes."""

    is_loading_orders: bool = False
    orders_ready: bool = False
    orders_revision: int = 0
    orders_error: str = ""
    order_action_pending: bool = False
    is_exporting: bool = False
    active_section: str = "orders"
    order_status_filter: str = "all"
    order_search_query: str = ""
    order_page: int = 1
    selected_order_id: int | None = None
    selected_return_request_id: int | None = None
    selected_receipt_request_id: int | None = None
    receipt_order_number: str = ""
    return_receipt_items: list[AdminReturnReceiptItemView] = []
    return_review_note: str = ""
    return_review_pending: bool = False
    return_receipt_pending: bool = False

    async def set_order_status_filter(self, value: str) -> EventSpec | None:
        """Filter Admin orders after rechecking the persisted Admin role."""
        try:
            principal, redirect_to = await self._require_current_role("admin")
        except SQLAlchemyError:
            self.auth_status = "anonymous"
            self.username = ""
            return rx.toast.error("Order filters could not be updated. Please retry.")
        if principal is None:
            return rx.redirect(redirect_to or "/login")
        allowed_filters = {
            "all",
            "pending",
            "processing",
            "completed",
            "cancelled",
            "rejected",
            "returned",
        }
        self.order_status_filter = (
            value if isinstance(value, str) and value in allowed_filters else "all"
        )
        self.order_page = 1
        return None

    async def set_order_search_query(self, value: str) -> EventSpec | None:
        """Search current order data after rechecking the persisted Admin role."""
        try:
            principal, redirect_to = await self._require_current_role("admin")
        except SQLAlchemyError:
            self.auth_status = "anonymous"
            self.username = ""
            return rx.toast.error("Order search could not be updated. Please retry.")
        if principal is None:
            return rx.redirect(redirect_to or "/login")
        self.order_search_query = value[:120] if isinstance(value, str) else ""
        self.order_page = 1
        return None

    async def clear_order_filters(self) -> EventSpec | None:
        """Clear search and status filters after checking Admin authorization."""
        try:
            principal, redirect_to = await self._require_current_role("admin")
        except SQLAlchemyError:
            self.auth_status = "anonymous"
            self.username = ""
            return rx.toast.error("Order filters could not be cleared. Please retry.")
        if principal is None:
            return rx.redirect(redirect_to or "/login")
        self.order_search_query = ""
        self.order_status_filter = "all"
        self.order_page = 1
        return None

    async def previous_order_page(self) -> EventSpec | None:
        """Go back one page while clamping to the latest result count."""
        try:
            principal, redirect_to = await self._require_current_role("admin")
        except SQLAlchemyError:
            self.auth_status = "anonymous"
            self.username = ""
            return rx.toast.error("Orders could not be loaded. Please retry.")
        if principal is None:
            return rx.redirect(redirect_to or "/login")

        try:
            async with SessionFactory.begin() as session:
                await require_role(
                    session,
                    client_token=self.router.session.client_token,
                    role="admin",
                )
                total_count = await count_admin_orders(
                    session,
                    search_query=self.order_search_query,
                    status_filter=self.order_status_filter,
                )
        except (AuthenticationRequired, AuthorizationDenied):
            self.orders_ready = False
            self.auth_status = "anonymous"
            self.username = ""
            return rx.redirect("/login")
        except SQLAlchemyError:
            return rx.toast.error("Orders could not be loaded. Please retry.")

        page_count = max(
            1,
            (total_count + ADMIN_ORDER_PAGE_SIZE - 1) // ADMIN_ORDER_PAGE_SIZE,
        )
        current_page = min(max(1, self.order_page), page_count)
        self.order_page = max(1, current_page - 1)
        return None

    async def next_order_page(self) -> EventSpec | None:
        """Advance within the current database-filtered result set."""
        try:
            principal, redirect_to = await self._require_current_role("admin")
        except SQLAlchemyError:
            self.auth_status = "anonymous"
            self.username = ""
            return rx.toast.error("Orders could not be loaded. Please retry.")
        if principal is None:
            return rx.redirect(redirect_to or "/login")

        try:
            async with SessionFactory.begin() as session:
                await require_role(
                    session,
                    client_token=self.router.session.client_token,
                    role="admin",
                )
                total_count = await count_admin_orders(
                    session,
                    search_query=self.order_search_query,
                    status_filter=self.order_status_filter,
                )
        except (AuthenticationRequired, AuthorizationDenied):
            self.orders_ready = False
            self.auth_status = "anonymous"
            self.username = ""
            return rx.redirect("/login")
        except SQLAlchemyError:
            return rx.toast.error("Orders could not be loaded. Please retry.")

        page_count = max(
            1,
            (total_count + ADMIN_ORDER_PAGE_SIZE - 1) // ADMIN_ORDER_PAGE_SIZE,
        )
        current_page = min(max(1, self.order_page), page_count)
        self.order_page = min(current_page + 1, page_count)
        return None

    def set_active_section(self, section: str) -> None:
        """Switch between the order list and return/refund queue."""
        if section in {"orders", "return_requests"}:
            self.active_section = section
            if section != "orders":
                self.selected_order_id = None

    def open_order_details(self, order_id: int) -> None:
        """Open the selected order's detail modal from the compact list."""
        if isinstance(order_id, bool) or not isinstance(order_id, int) or order_id < 1:
            return
        self.selected_order_id = order_id

    def set_order_detail_dialog_open(self, is_open: bool) -> None:
        """Clear the selected order when its controlled detail modal closes."""
        if not is_open:
            self.selected_order_id = None

    def open_return_request_review(self, request_id: int) -> None:
        """Open the selected request details; the decision is checked on submit."""
        if isinstance(request_id, bool) or not isinstance(request_id, int) or request_id < 1:
            return
        self.selected_return_request_id = request_id
        self.return_review_note = ""

    def set_return_review_note(self, note: str) -> None:
        """Limit review notes in state; the service validates again server-side."""
        self.return_review_note = note[:1000] if isinstance(note, str) else ""

    def close_return_request_review(self) -> None:
        """Clear the selected request unless a decision is being committed."""
        if self.return_review_pending:
            return
        self.selected_return_request_id = None
        self.return_review_note = ""

    def set_return_request_dialog_open(self, is_open: bool) -> None:
        """Keep the selected request in sync with the controlled detail dialog."""
        if not is_open:
            self.close_return_request_review()

    async def open_return_receipt_form(self, request_id: int) -> EventSpec | None:
        """Load the still-unreceived order quantities for an approved request."""
        if self.return_receipt_pending:
            return rx.toast.warning("A return receipt is already being saved.")
        try:
            principal, redirect_to = await self._require_current_role("admin")
        except SQLAlchemyError:
            return rx.toast.error("Return items could not be loaded. Please retry.")
        if principal is None:
            self.orders_ready = False
            return rx.redirect(redirect_to or "/login")

        try:
            async with SessionFactory.begin() as session:
                await require_role(
                    session,
                    client_token=self.router.session.client_token,
                    role="admin",
                )
                draft = await get_return_receipt_draft(
                    session,
                    request_id=request_id,
                )
        except (AuthenticationRequired, AuthorizationDenied):
            self.orders_ready = False
            self.auth_status = "anonymous"
            self.username = ""
            return rx.redirect("/login")
        except ReturnRequestError as exc:
            return rx.toast.error(str(exc))
        except SQLAlchemyError:
            return rx.toast.error("Return items could not be loaded. Please retry.")

        self.selected_return_request_id = None
        self.selected_receipt_request_id = draft.request_id
        self.receipt_order_number = draft.order_number
        self.return_receipt_items = [
            AdminReturnReceiptItemView(
                order_item_id=item.order_item_id,
                sku=item.sku,
                name=item.name,
                ordered_quantity=item.ordered_quantity,
                previously_received=item.previously_received,
                remaining_quantity=item.remaining_quantity,
            )
            for item in draft.items
        ]
        return None

    def set_return_receipt_received(self, order_item_id: int, value: str) -> None:
        """Update a received-quantity field for an item currently in the form."""
        if self.return_receipt_pending:
            return
        normalized = value[:10] if isinstance(value, str) else ""
        updated_items = []
        for item in self.return_receipt_items:
            if item.order_item_id != order_item_id:
                updated_items.append(item)
                continue
            restock_now = item.restock_now
            try:
                received_quantity = int(normalized)
                restock_quantity = int(restock_now)
                if received_quantity < 0:
                    received_quantity = 0
                if restock_quantity > received_quantity:
                    restock_now = str(received_quantity)
            except ValueError:
                pass
            updated_items.append(
                replace(item, received_now=normalized, restock_now=restock_now)
            )
        self.return_receipt_items = updated_items

    def set_return_receipt_restock(self, order_item_id: int, value: str) -> None:
        """Update the saleable/restock quantity for one received order item."""
        if self.return_receipt_pending:
            return
        normalized = value[:10] if isinstance(value, str) else ""
        self.return_receipt_items = [
            replace(item, restock_now=normalized)
            if item.order_item_id == order_item_id
            else item
            for item in self.return_receipt_items
        ]

    def close_return_receipt_form(self) -> None:
        """Discard unsaved quantities from the current physical receipt form."""
        if self.return_receipt_pending:
            return
        self.selected_receipt_request_id = None
        self.receipt_order_number = ""
        self.return_receipt_items = []

    async def save_return_receipt(self) -> EventSpec | None:
        """Commit received quantities and saleable stock in one Admin transaction."""
        request_id = self.selected_receipt_request_id
        if isinstance(request_id, bool) or not isinstance(request_id, int) or request_id < 1:
            return rx.toast.error("Open an approved return request first.")
        if self.return_receipt_pending:
            return rx.toast.warning("A return receipt is already being saved.")

        receipt_lines: list[ReturnReceiptLineInput] = []
        for item in self.return_receipt_items:
            try:
                received_quantity = int(item.received_now.strip())
                restock_quantity = int(item.restock_now.strip())
            except (AttributeError, ValueError):
                return rx.toast.error("Received and restock quantities must be whole numbers.")
            if received_quantity == 0 and restock_quantity == 0:
                continue
            receipt_lines.append(
                ReturnReceiptLineInput(
                    order_item_id=item.order_item_id,
                    quantity_received=received_quantity,
                    quantity_restocked=restock_quantity,
                )
            )
        if not receipt_lines:
            return rx.toast.error("Enter at least one quantity physically received.")

        self.return_receipt_pending = True
        try:
            async with SessionFactory.begin() as session:
                principal = await require_role(
                    session,
                    client_token=self.router.session.client_token,
                    role="admin",
                )
                outcome = await record_return_receipt(
                    session,
                    request_id=request_id,
                    lines=receipt_lines,
                    received_by_user_id=principal.user_id,
                    received_by_username=principal.username,
                )
        except (AuthenticationRequired, AuthorizationDenied):
            self.orders_ready = False
            self.auth_status = "anonymous"
            self.username = ""
            return rx.redirect("/login")
        except ReturnRequestError as exc:
            return rx.toast.error(str(exc))
        except SQLAlchemyError:
            return rx.toast.error(
                "Returned items could not be recorded. No receipt or stock changes were saved."
            )
        finally:
            self.return_receipt_pending = False

        self.selected_receipt_request_id = None
        self.receipt_order_number = ""
        self.return_receipt_items = []
        try:
            shared_state = await self.get_state(OrderInventorySyncState)
            published = await shared_state._publish_admin_change()
        except Exception:
            published = False
        if not published:
            return rx.toast.warning(
                "Receipt saved, but the live update signal failed. Refresh Admin orders."
            )

        completion = (
            "All ordered units have been received."
            if outcome.return_complete
            else f"{outcome.total_received_units} of {outcome.total_expected_units} units received so far."
        )
        return rx.toast.success(
            f"Recorded {outcome.received_units} received and {outcome.restocked_units} restocked for "
            f"{outcome.order_number}. {completion}"
        )

    @rx.var
    async def order_projection(self) -> AdminOrdersProjection:
        """Requery private orders with a timeout and a visible failure state."""
        try:
            return await asyncio.wait_for(
                self._build_order_projection(),
                timeout=12,
            )
        except TimeoutError:
            logger.exception("Admin order projection timed out.")
            return AdminOrdersProjection(
                orders=[],
                return_requests=[],
                error="Orders are taking too long to load. Select Retry to try again.",
            )
        except Exception:
            logger.exception("Admin order projection failed unexpectedly.")
            return AdminOrdersProjection(
                orders=[],
                return_requests=[],
                error="Orders could not be loaded. Select Retry to try again.",
            )

    async def _build_order_projection(self) -> AdminOrdersProjection:
        """Requery private order data on a push invalidation from any client."""
        try:
            shared_state = await self.get_state(OrderInventorySyncState)
            # Reading this value makes the cached async computed var depend on
            # the SharedState signal while the returned rows remain private.
            _revision = shared_state.revision
            _local_revision = self.orders_revision
            async with SessionFactory.begin() as session:
                await require_role(
                    session,
                    client_token=self.router.session.client_token,
                    role="admin",
                )
                total_count = await count_admin_orders(
                    session,
                    search_query=self.order_search_query,
                    status_filter=self.order_status_filter,
                )
                page_count = max(
                    1,
                    (total_count + ADMIN_ORDER_PAGE_SIZE - 1)
                    // ADMIN_ORDER_PAGE_SIZE,
                )
                current_page = min(max(1, self.order_page), page_count)
                records = await list_admin_orders_page(
                    session,
                    page=current_page,
                    page_size=ADMIN_ORDER_PAGE_SIZE,
                    search_query=self.order_search_query,
                    status_filter=self.order_status_filter,
                )
                return_requests = await list_admin_return_requests(
                    session,
                    order_ids=(
                        [order.order_id for order in records]
                        if self.active_section == "orders"
                        else None
                    ),
                )
                return_receipt_summaries = await get_return_receipt_summaries(
                    session,
                    request_ids=[request.request_id for request in return_requests],
                )
            return_request_views = []
            for request in return_requests:
                summary = return_receipt_summaries.get(request.request_id)
                return_request_views.append(
                    AdminReturnRequestView(
                    request_id=request.request_id,
                    order_id=request.order_id,
                    order_number=request.order_number,
                    customer_username=request.customer_username,
                    customer_email=request.customer_email,
                    status=request.status,
                    reason=request.reason,
                    admin_note=request.admin_note,
                    requested_at_display=_format_timestamp(request.requested_at),
                    reviewed_at_display=(
                        _format_timestamp(request.reviewed_at)
                        if request.reviewed_at
                        else ""
                    ),
                    reviewed_by_username=request.reviewed_by_username,
                    received_quantity=summary.received_quantity if summary else 0,
                    expected_quantity=summary.expected_quantity if summary else 0,
                    return_complete=summary.return_complete if summary else False,
                    receipt_history=[
                        AdminReturnReceiptHistoryView(
                            receipt_id=history.receipt_id,
                            received_at_display=_format_timestamp(history.received_at),
                            received_by_username=history.received_by_username,
                            items_summary=history.items_summary,
                        )
                        for history in (summary.receipt_history if summary else ())
                    ],
                )
                )
            return_status_by_order = {
                request.order_id: (
                    "returned"
                    if request.status == "approved" and request.return_complete
                    else "partially_returned"
                    if request.status == "approved" and request.received_quantity > 0
                    else "approved"
                )
                for request in return_request_views
                if request.status == "approved"
            }
            return AdminOrdersProjection(
                orders=[
                    AdminOrderView(
                        order_id=order.order_id,
                        order_number=order.order_number,
                        customer_username=order.customer_username,
                        customer_email=order.customer_email or "",
                        status=order.status,
                        return_status=return_status_by_order.get(order.order_id, ""),
                        is_rejected=(
                            order.is_cancelled and order.cancelled_by_role == "admin"
                        ),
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
                        status_history=to_status_history_views(order.status_history),
                    )
                    for order in records
                ],
                return_requests=return_request_views,
                error="",
                total_count=total_count,
                page_count=page_count,
                current_page=current_page,
            )
        except (AuthenticationRequired, AuthorizationDenied):
            return AdminOrdersProjection(orders=[], return_requests=[], error="")
        except SQLAlchemyError:
            return AdminOrdersProjection(
                orders=[],
                return_requests=[],
                error="Orders could not be loaded. Select Retry to try again.",
            )

    async def load_orders(self) -> EventSpec | None:
        """Load local order data without waiting for an optional live update feed."""
        if self.order_status_filter not in {
            "all",
            "pending",
            "processing",
            "completed",
            "cancelled",
            "rejected",
            "returned",
        }:
            self.order_status_filter = "all"
        if not isinstance(self.order_search_query, str):
            self.order_search_query = ""
        if (
            isinstance(self.order_page, bool)
            or not isinstance(self.order_page, int)
            or self.order_page < 1
        ):
            self.order_page = 1
        self.is_loading_orders = True
        self.orders_ready = False
        self.orders_error = ""
        try:
            principal, redirect_to = await asyncio.wait_for(
                self._require_current_role("admin"),
                timeout=10,
            )
        except TimeoutError:
            logger.exception("Admin order access check timed out.")
            principal, redirect_to = None, "/login"
            self.auth_status = "anonymous"
            self.username = ""
        except SQLAlchemyError:
            logger.exception("Admin order access check failed.")
            principal, redirect_to = None, "/login"
            self.auth_status = "anonymous"
            self.username = ""
        except Exception:
            logger.exception("Admin order initialization failed unexpectedly.")
            principal, redirect_to = None, "/login"
            self.auth_status = "anonymous"
            self.username = ""
        finally:
            self.is_loading_orders = False

        if principal is None:
            self.orders_ready = False
            self.pending_navigation = ""
            return rx.redirect(redirect_to or "/login")

        self.orders_revision += 1
        self.orders_ready = True
        self.pending_navigation = ""
        return None

    async def refresh_orders(self) -> EventSpec | None:
        """Reload local order data; live push updates are an optional enhancement."""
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
                transaction_principal = await require_role(
                    session,
                    client_token=self.router.session.client_token,
                    role="admin",
                )
                order = await set_order_status(
                    session,
                    order_id=order_id,
                    status=status,
                    actor_user_id=transaction_principal.user_id,
                    actor_username=transaction_principal.username,
                    actor_role=transaction_principal.role,
                )
                order_number = order.order_number
        except (AuthenticationRequired, AuthorizationDenied):
            self.orders_ready = False
            self.auth_status = "anonymous"
            self.username = ""
            self.order_action_pending = False
            return rx.redirect("/login")
        except (InvalidOrderStatusError, OrderNotFoundError) as exc:
            self.orders_error = str(exc)
            self.order_action_pending = False
            return rx.toast.error(self.orders_error)
        except SQLAlchemyError:
            self.orders_error = "Order status could not be saved. Please try again."
            self.order_action_pending = False
            return rx.toast.error(self.orders_error)
        self.order_action_pending = False
        self.orders_revision += 1
        accepted = status.strip().casefold() == "processing"

        try:
            shared_state = await self.get_state(OrderInventorySyncState)
            if not await shared_state._publish_admin_change():
                self.orders_error = (
                    "Status and user notification were saved. Refresh the user's order page "
                    "if the status has not appeared yet."
                )
                return rx.toast.warning(self.orders_error)
        except Exception:
            self.orders_error = (
                "Status and user notification were saved. Refresh the user's order page "
                "if the status has not appeared yet."
            )
            return rx.toast.warning(self.orders_error)

        self.orders_error = ""
        return rx.toast.success(
            f"{order_number} accepted. The user has been notified."
            if accepted
            else f"{order_number} status updated. The user has been notified."
        )

    async def accept_order(self, order_id: int) -> EventSpec | None:
        """Accept a pending order and start processing it."""
        return await self.change_order_status(order_id, "processing")

    async def reject_pending_order(self, order_id: int) -> EventSpec | None:
        """Reject a pending order and return its reserved stock atomically."""
        if isinstance(order_id, bool) or not isinstance(order_id, int) or order_id < 1:
            return rx.toast.error("That order could not be rejected.")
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

        self.orders_revision += 1
        try:
            shared_state = await self.get_state(OrderInventorySyncState)
            published = await shared_state._publish_admin_change()
        except Exception:
            published = False
        if not published:
            self.orders_error = (
                f"{order_number} was rejected and stock was returned. The user's notification "
                "is saved; refresh the order page if it has not appeared yet."
            )
            return rx.toast.warning(self.orders_error)

        self.orders_error = ""
        return rx.toast.success(
            f"{order_number} rejected. Stock was returned and the user was notified."
        )

    async def review_return_request(self, decision: str) -> EventSpec | None:
        """Approve/reject a pending request after verifying the Admin session."""
        request_id = self.selected_return_request_id
        if isinstance(request_id, bool) or not isinstance(request_id, int) or request_id < 1:
            return rx.toast.error("Choose a return/refund request to review.")
        if self.return_review_pending:
            return rx.toast.warning("A return/refund decision is already being saved.")

        self.return_review_pending = True
        try:
            async with SessionFactory.begin() as session:
                principal = await require_role(
                    session,
                    client_token=self.router.session.client_token,
                    role="admin",
                )
                await review_return_refund_request(
                    session,
                    request_id=request_id,
                    decision=decision,
                    admin_note=self.return_review_note,
                    reviewer_username=principal.username,
                )
        except (AuthenticationRequired, AuthorizationDenied):
            self.orders_ready = False
            self.auth_status = "anonymous"
            self.username = ""
            return rx.redirect("/login")
        except ReturnRequestError as exc:
            return rx.toast.error(str(exc))
        except SQLAlchemyError:
            return rx.toast.error(
                "The return/refund decision could not be saved. Please try again."
            )
        finally:
            self.return_review_pending = False

        self.selected_return_request_id = None
        self.return_review_note = ""
        try:
            shared_state = await self.get_state(OrderInventorySyncState)
            published = await shared_state._publish_admin_change()
        except Exception:
            published = False
        if not published:
            return rx.toast.warning(
                "Decision saved. Admin live updates failed; refresh the request list."
            )

        if decision.strip().casefold() == "approved":
            return rx.toast.success(
                "Return request approved. Record the items after they are physically received; only saleable units will be restocked."
            )
        return rx.toast.success("Return/refund request rejected and recorded.")

    async def logout(self) -> EventSpec:
        """Clear Admin order-page flags before revoking the persisted session."""
        self.orders_ready = False
        self.orders_error = ""
        self.is_loading_orders = False
        self.order_action_pending = False
        self.selected_return_request_id = None
        self.selected_receipt_request_id = None
        self.receipt_order_number = ""
        self.return_receipt_items = []
        self.return_review_note = ""
        self.return_review_pending = False
        self.return_receipt_pending = False
        self.active_section = "orders"
        self.order_status_filter = "all"
        self.order_search_query = ""
        self.order_page = 1
        self.selected_order_id = None
        return await self._logout()
