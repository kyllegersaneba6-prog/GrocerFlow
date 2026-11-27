"""Shared-state invalidation is minimal, authenticated, and post-commit."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any, TypeVar

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from reflex.istate.data import SessionData

from inventory_order.services.authentication import (
    authenticate,
    create_demo_user,
    create_initial_admin,
)
from inventory_order.services.catalog import create_product
from inventory_order.services.checkout import create_order_from_cart
from inventory_order.state import sync as sync_state_module
from inventory_order.state.sync import (
    ADMIN_ORDER_STOCK_FEED,
    OrderInventorySyncState,
)

ResultT = TypeVar("ResultT")


def run(coro: Coroutine[Any, Any, ResultT]) -> ResultT:
    return asyncio.run(coro)


def test_sync_signal_is_minimal_and_only_the_owning_user_can_publish(
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sync_state_module, "SessionFactory", session_factory)
    linked_tokens: list[str] = []
    linked_feed = type("LinkedFeed", (), {"revision": 0})()

    async def fake_link_to(self: OrderInventorySyncState, token: str):
        linked_tokens.append(token)
        return linked_feed

    monkeypatch.setattr(OrderInventorySyncState, "_link_to", fake_link_to)

    async def scenario() -> None:
        async with session_factory.begin() as session:
            admin = await create_initial_admin(
                session,
                username="sync.admin",
                email=None,
                password="Sync Admin Password!",
            )
            buyer = await create_demo_user(
                session,
                username="sync.buyer",
                email=None,
                password="Sync Buyer Password!",
            )
            other = await create_demo_user(
                session,
                username="sync.other",
                email=None,
                password="Sync Other Password!",
            )
            product = await create_product(
                session,
                sku="SYNC-MINIMAL-1",
                name="Private order item",
                price_centavos=750,
                stock=3,
            )
            buyer_id, product_id = buyer.id, product.id
            for account, password, token in (
                (admin, "Sync Admin Password!", "sync-admin-token"),
                (buyer, "Sync Buyer Password!", "sync-buyer-token"),
                (other, "Sync Other Password!", "sync-other-token"),
            ):
                await authenticate(
                    session,
                    identifier=account.username,
                    password=password,
                    client_token=token,
                )

        user_subscription = OrderInventorySyncState(_reflex_internal_init=True)
        user_subscription.rx_router_session = SessionData(
            client_token="sync-buyer-token"
        )
        assert await user_subscription._link_user_client()
        assert linked_feed.revision == 0
        assert linked_tokens == [ADMIN_ORDER_STOCK_FEED]

        result = await create_order_from_cart(
            session_factory,
            user_id=buyer_id,
            quantities={product_id: 1},
            expected_prices={product_id: 750},
            checkout_key="sync-test-committed-order",
        )

        # This signal carries one integer only; no order/customer fields are shared.
        assert set(OrderInventorySyncState.__annotations__) == {"revision"}
        assert "publish_user_checkout" not in OrderInventorySyncState.event_handlers
        assert "_publish_user_checkout" not in OrderInventorySyncState.event_handlers
        buyer_signal = OrderInventorySyncState(_reflex_internal_init=True)
        buyer_signal.rx_router_session = SessionData(client_token="sync-buyer-token")
        assert await buyer_signal._publish_user_checkout(order_id=result.order_id)
        assert linked_feed.revision == 1
        assert linked_tokens == [ADMIN_ORDER_STOCK_FEED, ADMIN_ORDER_STOCK_FEED]

        # A different User cannot announce another person's order.
        other_signal = OrderInventorySyncState(_reflex_internal_init=True)
        other_signal.rx_router_session = SessionData(client_token="sync-other-token")
        assert not await other_signal._link_admin_client()
        assert not await other_signal._publish_user_checkout(order_id=result.order_id)
        assert linked_feed.revision == 1
        assert linked_tokens == [ADMIN_ORDER_STOCK_FEED, ADMIN_ORDER_STOCK_FEED]

        # Admin cannot call the User-only publisher, even with a real order ID.
        admin_signal = OrderInventorySyncState(_reflex_internal_init=True)
        admin_signal.rx_router_session = SessionData(client_token="sync-admin-token")
        assert not await admin_signal._link_user_client()
        assert not await admin_signal._publish_user_checkout(order_id=result.order_id)
        assert linked_feed.revision == 1
        assert linked_tokens == [ADMIN_ORDER_STOCK_FEED, ADMIN_ORDER_STOCK_FEED]

    run(scenario())
