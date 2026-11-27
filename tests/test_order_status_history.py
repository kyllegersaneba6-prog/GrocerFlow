"""Chronological order status history and atomic audit coverage."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any, TypeVar

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from inventory_order.models import Order, OrderStatusEvent, Product
from inventory_order.services.authentication import create_demo_user, create_initial_admin
from inventory_order.services.catalog import create_product
from inventory_order.services.checkout import create_order_from_cart
from inventory_order.services.orders import (
    OrderCancellationError,
    cancel_order,
    list_admin_orders,
    list_user_orders,
    set_order_status,
)
from inventory_order.services.catalog import MAX_STORED_INTEGER

ResultT = TypeVar("ResultT")


def run(coro: Coroutine[Any, Any, ResultT]) -> ResultT:
    return asyncio.run(coro)


def test_checkout_and_admin_status_changes_record_actor_and_time(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        async with session_factory.begin() as session:
            admin = await create_initial_admin(
                session,
                username="timeline.admin",
                email=None,
                password="Timeline Admin Password!",
            )
            buyer = await create_demo_user(
                session,
                username="timeline.buyer",
                email=None,
                password="Timeline Buyer Password!",
            )
            product = await create_product(
                session,
                sku="TIMELINE-001",
                name="Timeline grocery",
                price_centavos=450,
                stock=4,
            )
            admin_id, admin_name = admin.id, admin.username
            buyer_id, product_id = buyer.id, product.id

        receipt = await create_order_from_cart(
            session_factory,
            user_id=buyer_id,
            quantities={product_id: 1},
            expected_prices={product_id: 450},
            checkout_key="status-history-checkout",
        )
        async with session_factory.begin() as session:
            await set_order_status(
                session,
                order_id=receipt.order_id,
                status="processing",
                actor_user_id=admin_id,
                actor_username=admin_name,
                actor_role="admin",
            )
            # A no-op status submission should not create a duplicate timeline row.
            await set_order_status(
                session,
                order_id=receipt.order_id,
                status="processing",
                actor_user_id=admin_id,
                actor_username=admin_name,
                actor_role="admin",
            )
            await set_order_status(
                session,
                order_id=receipt.order_id,
                status="completed",
                actor_user_id=admin_id,
                actor_username=admin_name,
                actor_role="admin",
            )

        async with session_factory() as session:
            user_orders = await list_user_orders(session, user_id=buyer_id)
            admin_orders = await list_admin_orders(session)
            events = list(
                (
                    await session.scalars(
                        select(OrderStatusEvent)
                        .where(OrderStatusEvent.order_id == receipt.order_id)
                        .order_by(OrderStatusEvent.changed_at, OrderStatusEvent.id)
                    )
                ).all()
            )
        assert len(events) == 3
        assert [event.status for event in events] == [
            "pending",
            "processing",
            "completed",
        ]
        assert [event.actor_username_snapshot for event in events] == [
            "timeline.buyer",
            "timeline.admin",
            "timeline.admin",
        ]
        assert [event.actor_role for event in events] == ["user", "admin", "admin"]
        assert all(events[index].changed_at <= events[index + 1].changed_at for index in range(2))
        assert user_orders[0].status_history == admin_orders[0].status_history
        assert user_orders[0].status_history[-1].status == "completed"
        assert user_orders[0].status_history[-1].actor_username == "timeline.admin"
        assert admin_orders[0].cancelled_at is None
        assert admin_orders[0].cancelled_by_username_snapshot is None

    run(scenario())


def test_user_cancellation_records_cancelled_event_within_stock_transaction(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        async with session_factory.begin() as session:
            buyer = await create_demo_user(
                session,
                username="timeline.cancel.buyer",
                email=None,
                password="Timeline Cancel Password!",
            )
            product = await create_product(
                session,
                sku="TIMELINE-CANCEL-1",
                name="Cancellation grocery",
                price_centavos=750,
                stock=2,
            )
            buyer_id, product_id, buyer_name = buyer.id, product.id, buyer.username
        receipt = await create_order_from_cart(
            session_factory,
            user_id=buyer_id,
            quantities={product_id: 1},
            expected_prices={product_id: 750},
            checkout_key="status-history-cancel-checkout",
        )

        async with session_factory.begin() as session:
            await cancel_order(
                session,
                order_id=receipt.order_id,
                actor_user_id=buyer_id,
                actor_username=buyer_name,
                actor_role="user",
                owner_user_id=buyer_id,
            )

        async with session_factory() as session:
            history = await list_user_orders(session, user_id=buyer_id)
            product_after = await session.get(Product, product_id)
            order = await session.get(Order, receipt.order_id)
        assert [event.status for event in history[0].status_history] == [
            "pending",
            "cancelled",
        ]
        assert history[0].status_history[-1].actor_username == buyer_name
        assert history[0].status_history[-1].actor_role == "user"
        assert product_after is not None and product_after.stock == 2
        assert order is not None and order.is_cancelled is True

    run(scenario())


def test_failed_cancellation_rolls_back_status_history_and_order_flag(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        async with session_factory.begin() as session:
            buyer = await create_demo_user(
                session,
                username="timeline.rollback.buyer",
                email=None,
                password="Timeline Rollback Password!",
            )
            product = await create_product(
                session,
                sku="TIMELINE-ROLLBACK-1",
                name="Rollback grocery",
                price_centavos=1200,
                stock=1,
            )
            buyer_id, product_id, buyer_name = buyer.id, product.id, buyer.username
        receipt = await create_order_from_cart(
            session_factory,
            user_id=buyer_id,
            quantities={product_id: 1},
            expected_prices={product_id: 1200},
            checkout_key="status-history-rollback-checkout",
        )
        async with session_factory.begin() as session:
            product_row = await session.get(Product, product_id)
            assert product_row is not None
            product_row.stock = MAX_STORED_INTEGER

        with pytest.raises(OrderCancellationError, match="restored safely"):
            async with session_factory.begin() as session:
                await cancel_order(
                    session,
                    order_id=receipt.order_id,
                    actor_user_id=buyer_id,
                    actor_username=buyer_name,
                    actor_role="user",
                    owner_user_id=buyer_id,
                )

        async with session_factory() as session:
            order = await session.get(Order, receipt.order_id)
            events = list(
                (
                    await session.scalars(
                        select(OrderStatusEvent).where(
                            OrderStatusEvent.order_id == receipt.order_id
                        )
                    )
                ).all()
            )
            product_row = await session.get(Product, product_id)
        assert order is not None and order.is_cancelled is False
        assert [event.status for event in events] == ["pending"]
        assert product_row is not None and product_row.stock == MAX_STORED_INTEGER

    run(scenario())
