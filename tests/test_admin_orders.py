"""Admin order details, status authorization, and persisted stock evidence."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any, TypeVar

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from reflex.istate.data import SessionData

from inventory_order.models import Order, OrderStatusEvent, Product
from inventory_order.services.authentication import (
    authenticate,
    create_demo_user,
    create_initial_admin,
)
from inventory_order.services.catalog import create_product
from inventory_order.services.checkout import create_order_from_cart
from inventory_order.services.orders import list_admin_orders
from inventory_order.state import admin_orders as admin_orders_state_module
from inventory_order.state import auth as auth_state_module
from inventory_order.state.admin_orders import AdminOrdersState

ResultT = TypeVar("ResultT")


def run(coro: Coroutine[Any, Any, ResultT]) -> ResultT:
    return asyncio.run(coro)


def test_admin_order_projection_has_customer_snapshots_total_and_timestamps(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        async with session_factory.begin() as session:
            buyer = await create_demo_user(
                session,
                username="order.customer",
                email="customer@example.test",
                password="Customer Password!",
            )
            product = await create_product(
                session,
                sku="ORDER-DETAIL-1",
                name="Snapshot notebook",
                price_centavos=1234,
                stock=3,
            )
            user_id, product_id = buyer.id, product.id

        checkout = await create_order_from_cart(
            session_factory,
            user_id=user_id,
            quantities={product_id: 2},
            expected_prices={product_id: 1234},
            checkout_key="admin-order-details-checkout",
        )

        async with session_factory() as session:
            orders = await list_admin_orders(session)
            product_after = await session.get(Product, product_id)
        assert len(orders) == 1
        order = orders[0]
        assert order.order_number == checkout.order_number
        assert order.customer_username == "order.customer"
        assert order.customer_email == "customer@example.test"
        assert order.total_centavos == 2468
        assert order.created_at <= order.updated_at
        assert len(order.items) == 1
        assert order.items[0].sku == "ORDER-DETAIL-1"
        assert order.items[0].name == "Snapshot notebook"
        assert order.items[0].quantity == 2
        assert order.items[0].unit_price_centavos == 1234
        assert product_after is not None and product_after.stock == 1

    run(scenario())


def test_only_admin_can_change_order_status_through_direct_event(
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(auth_state_module, "SessionFactory", session_factory)
    monkeypatch.setattr(admin_orders_state_module, "SessionFactory", session_factory)
    monkeypatch.setattr(auth_state_module.rx, "redirect", lambda route: route)

    class FeedStub:
        async def _link_admin_client(self) -> bool:
            return True

        async def _publish_admin_change(self) -> bool:
            return True

    async def get_feed(self, state_cls: type[object]) -> FeedStub:
        return FeedStub()

    monkeypatch.setattr(AdminOrdersState, "get_state", get_feed)

    async def scenario() -> None:
        async with session_factory.begin() as session:
            admin = await create_initial_admin(
                session,
                username="orders.admin",
                email=None,
                password="Orders Admin Password!",
            )
            buyer = await create_demo_user(
                session,
                username="orders.buyer",
                email=None,
                password="Orders Buyer Password!",
            )
            product = await create_product(
                session,
                sku="ORDER-AUTH-1",
                name="Authorized item",
                price_centavos=500,
                stock=5,
            )
            buyer_id, product_id = buyer.id, product.id
            await authenticate(
                session,
                identifier=admin.username,
                password="Orders Admin Password!",
                client_token="orders-admin-token",
            )
            await authenticate(
                session,
                identifier=buyer.username,
                password="Orders Buyer Password!",
                client_token="orders-user-token",
            )

        checkout = await create_order_from_cart(
            session_factory,
            user_id=buyer_id,
            quantities={product_id: 1},
            expected_prices={product_id: 500},
            checkout_key="admin-order-auth-checkout",
        )

        user_state = AdminOrdersState(_reflex_internal_init=True)
        user_state.rx_router_session = SessionData(client_token="orders-user-token")
        user_redirect = await AdminOrdersState.change_order_status.fn(
            user_state,
            checkout.order_id,
            "completed",
        )
        assert user_redirect == "/user"

        async with session_factory() as session:
            saved = await session.get(Order, checkout.order_id)
            product_after = await session.get(Product, product_id)
        assert saved is not None and saved.status == "pending"
        assert product_after is not None and product_after.stock == 4

        admin_state = AdminOrdersState(_reflex_internal_init=True)
        admin_state.rx_router_session = SessionData(client_token="orders-admin-token")
        assert await AdminOrdersState.load_orders.fn(admin_state) is None
        assert admin_state.orders_ready is True
        await AdminOrdersState.change_order_status.fn(
            admin_state,
            checkout.order_id,
            "processing",
        )
        async with session_factory() as session:
            saved = await session.get(Order, checkout.order_id)
            status_events = list(
                (
                    await session.scalars(
                        select(OrderStatusEvent)
                        .where(OrderStatusEvent.order_id == checkout.order_id)
                        .order_by(OrderStatusEvent.changed_at, OrderStatusEvent.id)
                    )
                ).all()
            )
        assert saved is not None and saved.status == "processing"
        assert [event.status for event in status_events] == ["pending", "processing"]
        assert status_events[-1].actor_username_snapshot == "orders.admin"
        assert status_events[-1].actor_role == "admin"

        await AdminOrdersState.change_order_status.fn(
            admin_state,
            checkout.order_id,
            "cancelled",
        )
        await AdminOrdersState.change_order_status.fn(
            admin_state,
            checkout.order_id,
            None,
        )
        async with session_factory() as session:
            saved = await session.get(Order, checkout.order_id)
        assert saved is not None and saved.status == "processing"

    run(scenario())
