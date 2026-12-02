"""Admin-only live projection of daily, weekly, monthly and yearly sales."""

from __future__ import annotations

from dataclasses import dataclass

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
from inventory_order.services.sales_dashboard import get_sales_dashboard_data
from inventory_order.state.auth import AuthState
from inventory_order.state.sync import OrderInventorySyncState


@dataclass(frozen=True, slots=True)
class DashboardProductRow:
    """Display-ready weekly product aggregate."""

    sku: str
    name: str
    units_sold: int
    order_value_display: str


@dataclass(frozen=True, slots=True)
class SalesDashboardProjection:
    """Client-safe aggregate with no customer or authentication information."""

    today_label: str
    today_order_count: int
    today_order_value_display: str
    week_label: str
    week_order_count: int
    week_order_value_display: str
    month_label: str
    month_order_count: int
    month_order_value_display: str
    year_label: str
    year_order_count: int
    year_order_value_display: str
    top_products: list[DashboardProductRow]
    error: str


def _empty_projection(error: str = "") -> SalesDashboardProjection:
    return SalesDashboardProjection(
        today_label="",
        today_order_count=0,
        today_order_value_display=format_price(0),
        week_label="",
        week_order_count=0,
        week_order_value_display=format_price(0),
        month_label="",
        month_order_count=0,
        month_order_value_display=format_price(0),
        year_label="",
        year_order_count=0,
        year_order_value_display=format_price(0),
        top_products=[],
        error=error,
    )


class SalesDashboardState(AuthState):
    """Requery Admin aggregates after a shared checkout/order invalidation."""

    dashboard_revision: int = 0
    dashboard_sync_warning: str = ""

    @rx.var
    async def sales_projection(self) -> SalesDashboardProjection:
        """Read persisted order totals only after verifying this Admin session."""
        try:
            shared_state = await self.get_state(OrderInventorySyncState)
            _shared_revision = shared_state.revision
            _local_revision = self.dashboard_revision
            async with SessionFactory.begin() as session:
                await require_role(
                    session,
                    client_token=self.router.session.client_token,
                    role="admin",
                )
                data = await get_sales_dashboard_data(session)
        except (AuthenticationRequired, AuthorizationDenied):
            return _empty_projection()
        except SQLAlchemyError:
            return _empty_projection("Sales summary could not be loaded. Please try again later.")

        return SalesDashboardProjection(
            today_label=data.today_label,
            today_order_count=data.today_order_count,
            today_order_value_display=format_price(data.today_order_value_centavos),
            week_label=data.week_label,
            week_order_count=data.week_order_count,
            week_order_value_display=format_price(data.week_order_value_centavos),
            month_label=data.month_label,
            month_order_count=data.month_order_count,
            month_order_value_display=format_price(data.month_order_value_centavos),
            year_label=data.year_label,
            year_order_count=data.year_order_count,
            year_order_value_display=format_price(data.year_order_value_centavos),
            top_products=[
                DashboardProductRow(
                    sku=product.sku,
                    name=product.name,
                    units_sold=product.units_sold,
                    order_value_display=format_price(product.order_value_centavos),
                )
                for product in data.top_products
            ],
            error="",
        )

    async def load_dashboard(self) -> EventSpec | None:
        """Protect the Admin dashboard and subscribe it to order invalidations."""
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
            self.dashboard_sync_warning = ""
        except Exception:
            self.dashboard_sync_warning = (
                "Live updates could not be connected. The summary may not update automatically."
            )
            self.dashboard_revision += 1
            return rx.toast.warning(self.dashboard_sync_warning, duration=5000)
        self.dashboard_revision += 1
        return None
