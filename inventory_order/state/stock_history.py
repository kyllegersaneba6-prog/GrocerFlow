"""Admin-only stock movement history projection and page-load events."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import reflex as rx
from reflex.event import EventSpec
from sqlalchemy.exc import SQLAlchemyError

from inventory_order.db import SessionFactory
from inventory_order.services.authentication import (
    AuthenticationRequired,
    AuthorizationDenied,
    require_role,
)
from inventory_order.services.stock_history import (
    count_stock_movements,
    list_stock_movement_page,
)
from inventory_order.models.stock_movement import StockMovement
from inventory_order.state.auth import AuthState
from inventory_order.state.sync import OrderInventorySyncState


HISTORY_PAGE_SIZE = 25


@dataclass(frozen=True, slots=True)
class StockMovementRow:
    """Safe, display-ready projection of one private Admin audit record."""

    product_name: str
    sku: str
    movement_type: str
    movement_label: str
    quantity_delta: str
    stock_before: int
    stock_after: int
    reason: str
    actor_username: str
    order_number: str
    created_at: str


@dataclass(frozen=True, slots=True)
class StockHistoryProjection:
    """One bounded page of movement rows plus its search result count."""

    movements: list[StockMovementRow]
    total_count: int
    page_count: int
    error_message: str = ""


def _format_timestamp(value: datetime) -> str:
    return value.strftime("%b %d, %Y %I:%M:%S %p UTC")


class StockHistoryState(AuthState):
    """Requery private stock history after shared order/stock invalidations."""

    local_revision: int = 0
    is_loading_history: bool = False
    history_error: str = ""
    search_query: str = ""
    history_page: int = 1

    def _movement_row(self, movement: StockMovement) -> StockMovementRow:
        """Convert a database audit row to its safe display projection."""
        labels = {
            "initial": "Initial stock",
            "adjustment": "Adjustment",
            "sale": "Sale",
        }
        return StockMovementRow(
            product_name=movement.product_name_snapshot,
            sku=movement.sku_snapshot,
            movement_type=movement.movement_type,
            movement_label=(
                "Order return"
                if movement.movement_type == "adjustment"
                and movement.reason.startswith("Cancelled order ")
                else labels.get(movement.movement_type, "Stock change")
            ),
            quantity_delta=(
                f"+{movement.quantity_delta}"
                if movement.quantity_delta > 0
                else str(movement.quantity_delta)
            ),
            stock_before=movement.stock_before,
            stock_after=movement.stock_after,
            reason=movement.reason,
            actor_username=movement.actor_username_snapshot,
            order_number=movement.order_number_snapshot or "—",
            created_at=_format_timestamp(movement.created_at),
        )

    @rx.var
    async def history_projection(self) -> StockHistoryProjection:
        """Query one authorized page and its count after shared invalidations."""
        try:
            shared_state = await self.get_state(OrderInventorySyncState)
            _shared_revision = shared_state.revision
            _local_revision = self.local_revision
            async with SessionFactory.begin() as session:
                await require_role(
                    session,
                    client_token=self.router.session.client_token,
                    role="admin",
                )
                total_count = await count_stock_movements(
                    session,
                    search_query=self.search_query,
                )
                movements = await list_stock_movement_page(
                    session,
                    page=self.history_page,
                    page_size=HISTORY_PAGE_SIZE,
                    search_query=self.search_query,
                )
        except (AuthenticationRequired, AuthorizationDenied):
            return StockHistoryProjection([], 0, 1)
        except SQLAlchemyError:
            return StockHistoryProjection(
                [],
                0,
                1,
                "Stock history could not be loaded. Please try again.",
            )

        page_count = max(1, (total_count + HISTORY_PAGE_SIZE - 1) // HISTORY_PAGE_SIZE)
        return StockHistoryProjection(
            movements=[self._movement_row(movement) for movement in movements],
            total_count=total_count,
            page_count=page_count,
        )

    async def load_history(self) -> EventSpec | None:
        """Guard the route and subscribe this Admin client to change signals."""
        try:
            principal, redirect_to = await self._require_current_role("admin")
        except SQLAlchemyError:
            self.auth_status = "anonymous"
            self.username = ""
            principal, redirect_to = None, "/login"
        if principal is None:
            return rx.redirect(redirect_to or "/login")

        try:
            shared_state = await self.get_state(OrderInventorySyncState)
            if not await shared_state._link_admin_client():
                return rx.redirect("/login")
        except Exception:
            self.history_error = "Live history updates could not be connected. Please reload."
            return rx.toast.error(self.history_error)

        self.is_loading_history = True
        try:
            async with SessionFactory.begin() as session:
                await require_role(
                    session,
                    client_token=self.router.session.client_token,
                    role="admin",
                )
                await count_stock_movements(session)
            self.local_revision += 1
            self.history_error = ""
        except (AuthenticationRequired, AuthorizationDenied):
            return rx.redirect("/login")
        except SQLAlchemyError:
            self.history_error = "Stock history could not be loaded. Please try again."
            return rx.toast.error(self.history_error)
        finally:
            self.is_loading_history = False
        return None

    async def set_search_query(self, value: str) -> EventSpec | None:
        """Update the search only for the currently authorized Admin."""
        try:
            principal, redirect_to = await self._require_current_role("admin")
        except SQLAlchemyError:
            self.auth_status = "anonymous"
            self.username = ""
            return rx.toast.error("Stock history search could not be updated.")
        if principal is None:
            self.search_query = ""
            return rx.redirect(redirect_to or "/login")
        self.search_query = value[:120]
        self.history_page = 1
        return None

    async def previous_history_page(self) -> EventSpec | None:
        """Move to the previous page after rechecking the Admin role."""
        try:
            principal, redirect_to = await self._require_current_role("admin")
        except SQLAlchemyError:
            self.auth_status = "anonymous"
            self.username = ""
            return rx.toast.error("Stock history could not be loaded. Please retry.")
        if principal is None:
            return rx.redirect(redirect_to or "/login")
        self.history_page = max(1, self.history_page - 1)
        return None

    async def next_history_page(self) -> EventSpec | None:
        """Move forward by one page while enforcing the current result bounds."""
        try:
            principal, redirect_to = await self._require_current_role("admin")
        except SQLAlchemyError:
            self.auth_status = "anonymous"
            self.username = ""
            return rx.toast.error("Stock history could not be loaded. Please retry.")
        if principal is None:
            return rx.redirect(redirect_to or "/login")

        try:
            async with SessionFactory.begin() as session:
                await require_role(
                    session,
                    client_token=self.router.session.client_token,
                    role="admin",
                )
                total_count = await count_stock_movements(
                    session,
                    search_query=self.search_query,
                )
        except SQLAlchemyError:
            self.auth_status = "anonymous"
            self.username = ""
            return rx.toast.error("Stock history could not be loaded. Please retry.")
        except (AuthenticationRequired, AuthorizationDenied):
            self.auth_status = "anonymous"
            self.username = ""
            return rx.redirect("/login")
        page_count = max(1, (total_count + HISTORY_PAGE_SIZE - 1) // HISTORY_PAGE_SIZE)
        self.history_page = min(
            self.history_page + 1,
            page_count,
        )
        return None


    async def logout(self) -> EventSpec:
        """Remove stale audit rows from this browser before revoking its session."""
        self.local_revision += 1
        self.search_query = ""
        self.history_page = 1
        return await self._logout()
