"""Notification creation, role isolation, and read-state tests."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any, TypeVar

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from inventory_order.models import Notification
from inventory_order.services.authentication import (
    authenticate,
    create_demo_user,
    create_initial_admin,
)
from inventory_order.services.catalog import create_product
from inventory_order.services.notifications import (
    list_current_notifications,
    mark_current_notification_read,
)
from inventory_order.services.orders import set_order_status
from inventory_order.services.checkout import create_order_from_cart

ResultT = TypeVar("ResultT")


def run(coro: Coroutine[Any, Any, ResultT]) -> ResultT:
    return asyncio.run(coro)


def test_checkout_status_and_low_stock_notifications_are_scoped_and_persisted(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        async with session_factory.begin() as session:
            admin = await create_initial_admin(
                session,
                username="notify.admin",
                email=None,
                password="Notification Admin Password!",
            )
            customer = await create_demo_user(
                session,
                username="notify.customer",
                email=None,
                password="Notification Customer Password!",
            )
            other_customer = await create_demo_user(
                session,
                username="notify.other",
                email=None,
                password="Notification Other User Password!",
            )
            product = await create_product(
                session,
                sku="RICE-001",
                name="Rice pack",
                price_centavos=3500,
                stock=6,
                low_stock_threshold=5,
                over_stock_threshold=100,
            )
            await authenticate(
                session,
                identifier=admin.username,
                password="Notification Admin Password!",
                client_token="notify-admin-tab",
            )
            await authenticate(
                session,
                identifier=customer.username,
                password="Notification Customer Password!",
                client_token="notify-customer-tab",
            )
            await authenticate(
                session,
                identifier=other_customer.username,
                password="Notification Other User Password!",
                client_token="notify-other-tab",
            )

        first_order = await create_order_from_cart(
            session_factory,
            user_id=customer.id,
            quantities={product.id: 2},
            expected_prices={product.id: 3500},
            checkout_key="notify-first-order",
        )
        # A second purchase while the product remains low must not spam another
        # low-stock alert; it still produces its own new-order alert.
        await create_order_from_cart(
            session_factory,
            user_id=customer.id,
            quantities={product.id: 1},
            expected_prices={product.id: 3500},
            checkout_key="notify-second-order",
        )

        async with session_factory.begin() as session:
            await set_order_status(
                session,
                order_id=first_order.order_id,
                status="processing",
                actor_user_id=admin.id,
                actor_username=admin.username,
                actor_role="admin",
            )

        async with session_factory.begin() as session:
            admin_principal, admin_notifications = await list_current_notifications(
                session,
                client_token="notify-admin-tab",
            )
            customer_principal, customer_notifications = await list_current_notifications(
                session,
                client_token="notify-customer-tab",
            )
            other_principal, other_notifications = await list_current_notifications(
                session,
                client_token="notify-other-tab",
            )
        assert admin_principal.role == "admin"
        assert customer_principal.user_id == customer.id
        assert other_principal.user_id == other_customer.id
        assert [item.kind for item in admin_notifications].count("admin_new_order") == 2
        low_stock = [
            item for item in admin_notifications if item.kind == "admin_low_stock"
        ]
        assert len(low_stock) == 1
        assert "4 unit(s) remaining" in low_stock[0].message
        assert len(customer_notifications) == 1
        assert customer_notifications[0].kind == "user_order_status"
        assert "now Processing" in customer_notifications[0].message
        assert other_notifications == []

        async with session_factory.begin() as session:
            # A different authenticated account cannot read or mark this row.
            assert not await mark_current_notification_read(
                session,
                client_token="notify-customer-tab",
                notification_id=low_stock[0].id,
            )
            assert await mark_current_notification_read(
                session,
                client_token="notify-admin-tab",
                notification_id=low_stock[0].id,
            )
            persisted = await session.scalar(
                select(Notification).where(Notification.id == low_stock[0].id)
            )
            assert persisted is not None
            assert persisted.read_at is not None

    run(scenario())
