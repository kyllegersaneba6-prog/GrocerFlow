"""Admin-only stock movement history projection and refresh events."""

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
from inventory_order.services.stock_history import list_recent_stock_movements
from inventory_order.state.auth import AuthState
from inventory_order.state.sync import OrderInventorySyncState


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


def _format_timestamp(value: datetime) -> str:
    return value.strftime("%b %d, %Y %I:%M:%S %p UTC")


class StockHistoryState(AuthState):
    """Requery private stock history after shared order/stock invalidations."""

    local_revision: int = 0
    is_loading_history: bool = False
    history_error: str = ""

    @rx.var
    async def live_movements(self) -> list[StockMovementRow]:
        """Query the latest rows only after confirming this client's Admin role."""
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
                movements = await list_recent_stock_movements(session)
        except (AuthenticationRequired, AuthorizationDenied):
            return []
        except SQLAlchemyError:
            return []

        labels = {"initial": "Initial stock", "adjustment": "Adjustment", "sale": "Sale"}
        return [
            StockMovementRow(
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
            for movement in movements
        ]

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
                await list_recent_stock_movements(session)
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


    async def refresh_history(self) -> EventSpec | None:
        """Refresh this page's view from the authoritative database."""
        return await self.load_history()

    async def logout(self) -> EventSpec:
        """Remove stale audit rows from this browser before revoking its session."""
        self.local_revision += 1
        return await self._logout()
