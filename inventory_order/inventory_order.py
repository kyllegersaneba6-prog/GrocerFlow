"""Reflex app registration for the authentication phase."""

from __future__ import annotations

import reflex as rx

from inventory_order.components.server_connection import server_connection_overlay

# Import the model base and tables when Reflex scans the app for migrations.
from inventory_order.models import (  # noqa: F401
    AuthSession,
    Base,
    Order,
    OrderItem,
    OrderReturnReceipt,
    OrderReturnReceiptItem,
    Product,
    StockReceipt,
    StockReceiptItem,
    StockMovement,
    Supplier,
    User,
)
from inventory_order.pages.admin_orders import admin_orders_page
from inventory_order.pages.auth import login_page, register_page
from inventory_order.pages.inventory import inventory_page
from inventory_order.pages.orders import order_history_page
from inventory_order.pages.shop import shop_page
from inventory_order.pages.stock_history import stock_history_page
from inventory_order.pages.protected import (
    admin_home_page,
    user_private_view_page,
)
from inventory_order.state.admin_orders import AdminOrdersState
from inventory_order.state.auth import AuthState, UserHomeState
from inventory_order.state.inventory import InventoryState
from inventory_order.state.orders import UserOrdersState
from inventory_order.state.sales_dashboard import SalesDashboardState
from inventory_order.state.shop import ShopState
from inventory_order.state.stock_history import StockHistoryState
from inventory_order.state.sync import OrderInventorySyncState  # noqa: F401

# Register the SQLAlchemy declarative base so Reflex 0.10.0's migration
# commands discover these tables instead of only managing rx.Model tables.
rx.ModelRegistry.register(Base)


app = rx.App(
    stylesheets=["/styles.css"],
    head_components=[
        rx.el.meta(
            name="viewport",
            content="width=device-width, initial-scale=1, viewport-fit=cover",
        ),
        rx.el.link(rel="icon", type="image/svg+xml", href="/favicon.svg"),
    ],
)
app.app_wraps[(5, "Overlay")] = (
    lambda stateful: server_connection_overlay() if stateful else None
)
app.add_page(
    login_page,
    route="/login",
    title="GrocerFlow | Sign in",
    on_load=AuthState.redirect_if_authenticated,
)
app.add_page(
    register_page,
    route="/register",
    title="GrocerFlow | Create account",
    on_load=AuthState.redirect_if_authenticated,
)
app.add_page(
    rx.center(rx.spinner(), min_height="100vh"),
    route="/",
    title="GrocerFlow",
    on_load=AuthState.route_home,
)
app.add_page(
    admin_home_page,
    route="/admin",
    title="GrocerFlow | Admin",
    on_load=SalesDashboardState.load_dashboard,
)
app.add_page(
    inventory_page,
    route="/admin/inventory",
    title="GrocerFlow | Inventory",
    on_load=InventoryState.load_inventory,
)
app.add_page(
    stock_history_page,
    route="/admin/stock-history",
    title="GrocerFlow | Stock history",
    on_load=StockHistoryState.load_history,
)
app.add_page(
    admin_orders_page,
    route="/admin/orders",
    title="GrocerFlow | Orders",
    on_load=AdminOrdersState.load_orders,
)
app.add_page(
    shop_page,
    route="/user",
    title="GrocerFlow | Shop",
    on_load=ShopState.load_shop,
)
app.add_page(
    order_history_page,
    route="/user/orders",
    title="GrocerFlow | My orders",
    on_load=UserOrdersState.load_orders,
)
app.add_page(
    user_private_view_page,
    route="/user/account",
    title="GrocerFlow | My account",
    on_load=UserHomeState.load_user_home,
)
