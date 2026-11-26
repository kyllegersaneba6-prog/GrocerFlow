"""Checkout and history Reflex event acceptance tests."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any, TypeVar

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from reflex.istate.data import SessionData

from inventory_order.models import Order, Product
from inventory_order.services.accounts import create_account
from inventory_order.services.authentication import authenticate, hash_password
from inventory_order.services.catalog import create_product
from inventory_order.state import auth as auth_state_module
from inventory_order.state import orders as orders_state_module
from inventory_order.state import shop as shop_state_module
from inventory_order.state.orders import UserOrdersState
from inventory_order.state.shop import ShopState
from inventory_order.state.sync import OrderInventorySyncState

ResultT = TypeVar("ResultT")


def run(coro: Coroutine[Any, Any, ResultT]) -> ResultT:
    return asyncio.run(coro)


def test_price_reconfirmation_checkout_history_and_duplicate_event_are_safe(
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(auth_state_module, "SessionFactory", session_factory)
    monkeypatch.setattr(shop_state_module, "SessionFactory", session_factory)
    monkeypatch.setattr(orders_state_module, "SessionFactory", session_factory)
    monkeypatch.setattr(auth_state_module.rx, "redirect", lambda route: route)

    async def scenario() -> None:
        async with session_factory.begin() as session:
            buyer = await create_account(
                session,
                username="checkout.buyer",
                password_hash=hash_password("Checkout Buyer Password!"),
            )
            other = await create_account(
                session,
                username="checkout.other",
                password_hash=hash_password("Checkout Other Password!"),
            )
            admin = await create_account(
                session,
                username="checkout.admin",
                password_hash=hash_password("Checkout Admin Password!"),
                role="admin",
            )
            product = await create_product(
                session,
                sku="CHECKOUT-PRICE",
                name="Price changes at checkout",
                price_centavos=1500,
                stock=5,
            )
            product_id = product.id
            for account, token, password in (
                (buyer, "checkout-user", "Checkout Buyer Password!"),
                (other, "checkout-other", "Checkout Other Password!"),
                (admin, "checkout-admin", "Checkout Admin Password!"),
            ):
                await authenticate(
                    session,
                    identifier=account.username,
                    password=password,
                    client_token=token,
                )

        state = ShopState(_reflex_internal_init=True)
        state.rx_router_session = SessionData(client_token="checkout-user")
        await ShopState.load_shop.fn(state)
        await ShopState.add_to_cart.fn(state, product_id)

        # The cart's server-held add-time price is not overwritten on refresh.
        async with session_factory.begin() as session:
            saved = await session.get(Product, product_id)
            assert saved is not None
            saved.price_centavos = 2500
        await ShopState.start_checkout.fn(state)
        assert state.checkout_confirmation_open is True
        assert "₱15.00" in state.checkout_price_warning
        assert "₱25.00" in state.checkout_price_warning
        assert state.checkout_total_display == "₱25.00"

        # Another price change after review forces another explicit confirmation.
        async with session_factory.begin() as session:
            saved = await session.get(Product, product_id)
            assert saved is not None
            saved.price_centavos = 3000
        await ShopState.confirm_checkout.fn(state)
        assert state.checkout_confirmation_open is True
        assert "confirm again" in state.notice.casefold()
        assert state.checkout_total_display == "₱30.00"
        assert state.cart_items[0].quantity == 1
        async with session_factory() as session:
            saved = await session.get(Product, product_id)
            assert saved is not None and saved.stock == 5
            assert await session.scalar(select(func.count()).select_from(Order)) == 0

        await ShopState.confirm_checkout.fn(state)
        order_number = state.last_order_number
        assert order_number.startswith("O")
        assert state.last_order_total_display == "₱30.00"
        assert state.cart_items == []
        assert state.cart_total_display == "₱0.00"
        assert state.catalog_products[0].stock == 4
        assert "No payment was processed" in state.notice

        # Simulate a duplicate framework event after the successful reply was lost.
        await ShopState.confirm_checkout.fn(state)
        assert state.last_order_number == order_number
        async with session_factory() as session:
            saved = await session.get(Product, product_id)
            order_count = await session.scalar(select(func.count()).select_from(Order))
        assert saved is not None and saved.stock == 4
        assert order_count == 1

        buyer_history = UserOrdersState(_reflex_internal_init=True)
        buyer_history.rx_router_session = SessionData(client_token="checkout-user")
        await UserOrdersState.load_orders.fn(buyer_history)
        assert len(buyer_history.orders) == 1
        assert buyer_history.orders[0].order_number == order_number
        assert buyer_history.orders[0].status == "pending"
        assert buyer_history.orders[0].total_display == "₱30.00"
        assert "Price changes at checkout" in buyer_history.orders[0].items_summary

        other_history = UserOrdersState(_reflex_internal_init=True)
        other_history.rx_router_session = SessionData(client_token="checkout-other")
        await UserOrdersState.load_orders.fn(other_history)
        assert other_history.orders == []

        admin_history = UserOrdersState(_reflex_internal_init=True)
        admin_history.rx_router_session = SessionData(client_token="checkout-admin")
        admin_history.orders = list(buyer_history.orders)
        assert await UserOrdersState.load_orders.fn(admin_history) == "/admin"
        assert admin_history.orders == []

        anonymous_history = UserOrdersState(_reflex_internal_init=True)
        anonymous_history.rx_router_session = SessionData(client_token="no-order-session")
        anonymous_history.orders = list(buyer_history.orders)
        assert await UserOrdersState.load_orders.fn(anonymous_history) == "/login"
        assert anonymous_history.orders == []

        admin_shop = ShopState(_reflex_internal_init=True)
        admin_shop.rx_router_session = SessionData(client_token="checkout-admin")
        admin_shop._checkout_key = "forged-admin-key"
        admin_shop._pending_checkout_quantities = {product_id: 1}
        admin_shop._pending_checkout_prices = {product_id: 3000}
        assert await ShopState.confirm_checkout.fn(admin_shop) == "/admin"
        async with session_factory() as session:
            saved = await session.get(Product, product_id)
            assert saved is not None and saved.stock == 4

    run(scenario())


def test_insufficient_stock_checkout_preserves_other_valid_cart_lines(
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(auth_state_module, "SessionFactory", session_factory)
    monkeypatch.setattr(shop_state_module, "SessionFactory", session_factory)
    monkeypatch.setattr(auth_state_module.rx, "redirect", lambda route: route)

    async def scenario() -> None:
        async with session_factory.begin() as session:
            buyer = await create_account(
                session,
                username="checkout.stock",
                password_hash=hash_password("Checkout Stock Password!"),
            )
            product_a = await create_product(
                session,
                sku="CHECK-STOCK-A",
                name="Valid cart line",
                price_centavos=100,
                stock=4,
            )
            product_b = await create_product(
                session,
                sku="CHECK-STOCK-B",
                name="Unavailable at confirm",
                price_centavos=200,
                stock=3,
            )
            product_a_id, product_b_id = product_a.id, product_b.id
            await authenticate(
                session,
                identifier=buyer.username,
                password="Checkout Stock Password!",
                client_token="checkout-stock-user",
            )

        state = ShopState(_reflex_internal_init=True)
        state.rx_router_session = SessionData(client_token="checkout-stock-user")
        await ShopState.load_shop.fn(state)
        await ShopState.add_to_cart.fn(state, product_a_id)
        await ShopState.add_to_cart.fn(state, product_b_id)
        await ShopState.start_checkout.fn(state)

        async with session_factory.begin() as session:
            product_b = await session.get(Product, product_b_id)
            assert product_b is not None
            product_b.stock = 0
        await ShopState.confirm_checkout.fn(state)

        assert state.checkout_confirmation_open is False
        assert "Only 0 unit(s)" in state.notice
        assert [line.product_id for line in state.cart_items] == [product_a_id]
        assert state.cart_subtotal_centavos == 100
        async with session_factory() as session:
            product_a = await session.get(Product, product_a_id)
            product_b = await session.get(Product, product_b_id)
            order_count = await session.scalar(select(func.count()).select_from(Order))
        assert product_a is not None and product_a.stock == 4
        assert product_b is not None and product_b.stock == 0
        assert order_count == 0

    run(scenario())


def test_database_error_keeps_cart_and_checkout_attempt_for_safe_retry(
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(auth_state_module, "SessionFactory", session_factory)
    monkeypatch.setattr(shop_state_module, "SessionFactory", session_factory)
    monkeypatch.setattr(auth_state_module.rx, "redirect", lambda route: route)

    async def scenario() -> None:
        async with session_factory.begin() as session:
            buyer = await create_account(
                session,
                username="checkout.db-error",
                password_hash=hash_password("Checkout DB Error Password!"),
            )
            product = await create_product(
                session,
                sku="CHECK-DB-ERROR",
                name="Retryable order",
                price_centavos=250,
                stock=3,
            )
            product_id = product.id
            await authenticate(
                session,
                identifier=buyer.username,
                password="Checkout DB Error Password!",
                client_token="checkout-db-error-user",
            )

        state = ShopState(_reflex_internal_init=True)
        state.rx_router_session = SessionData(client_token="checkout-db-error-user")
        await ShopState.load_shop.fn(state)
        await ShopState.add_to_cart.fn(state, product_id)
        await ShopState.start_checkout.fn(state)
        checkout_key = state._checkout_key
        original_service = shop_state_module.create_order_from_cart

        async def fail_temporarily(*args: Any, **kwargs: Any):
            raise shop_state_module.SQLAlchemyError("test database failure")

        monkeypatch.setattr(shop_state_module, "create_order_from_cart", fail_temporarily)
        await ShopState.confirm_checkout.fn(state)
        assert "could not be confirmed" in state.notice
        assert state.cart_items[0].product_id == product_id
        assert state.cart_total_display == "₱2.50"
        assert state._checkout_key == checkout_key
        async with session_factory() as session:
            product_after = await session.get(Product, product_id)
            assert product_after is not None and product_after.stock == 3
            assert await session.scalar(select(func.count()).select_from(Order)) == 0

        monkeypatch.setattr(shop_state_module, "create_order_from_cart", original_service)
        await ShopState.confirm_checkout.fn(state)
        assert state.cart_items == []
        assert state.last_order_number != ""

    run(scenario())


def test_committed_checkout_retry_recovers_cart_and_shared_invalidation(
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A lost commit acknowledgement is recovered once through checkout idempotency."""
    monkeypatch.setattr(auth_state_module, "SessionFactory", session_factory)
    monkeypatch.setattr(shop_state_module, "SessionFactory", session_factory)
    monkeypatch.setattr(auth_state_module.rx, "redirect", lambda route: route)

    async def scenario() -> None:
        async with session_factory.begin() as session:
            buyer = await create_account(
                session,
                username="checkout.ambiguous",
                password_hash=hash_password("Checkout Ambiguous Password!"),
            )
            product = await create_product(
                session,
                sku="CHECK-AMBIGUOUS",
                name="Ambiguous response item",
                price_centavos=425,
                stock=2,
            )
            product_id = product.id
            await authenticate(
                session,
                identifier=buyer.username,
                password="Checkout Ambiguous Password!",
                client_token="checkout-ambiguous-user",
            )

        state = ShopState(_reflex_internal_init=True)
        state.rx_router_session = SessionData(client_token="checkout-ambiguous-user")
        await ShopState.load_shop.fn(state)
        await ShopState.add_to_cart.fn(state, product_id)
        await ShopState.start_checkout.fn(state)
        checkout_key = state._checkout_key
        original_service = shop_state_module.create_order_from_cart
        first_call = True

        async def commit_then_lose_ack(*args: Any, **kwargs: Any):
            nonlocal first_call
            result = await original_service(*args, **kwargs)
            if first_call:
                first_call = False
                raise shop_state_module.SQLAlchemyError("response lost after commit")
            return result

        monkeypatch.setattr(
            shop_state_module,
            "create_order_from_cart",
            commit_then_lose_ack,
        )

        invalidations: list[int] = []

        class FakeSyncFeed:
            async def _publish_user_checkout(self, *, order_id: int) -> bool:
                invalidations.append(order_id)
                return True

        feed = FakeSyncFeed()

        async def fake_get_state(
            self: ShopState,
            state_cls: type[OrderInventorySyncState],
        ) -> FakeSyncFeed:
            assert state_cls is OrderInventorySyncState
            return feed

        monkeypatch.setattr(ShopState, "get_state", fake_get_state)

        await ShopState.confirm_checkout.fn(state)
        assert state._checkout_outcome_unknown is True
        assert state._checkout_key == checkout_key
        assert len(state.cart_items) == 1

        # Direct cart events cannot discard the key needed to resolve ambiguity.
        await ShopState.clear_cart.fn(state)
        assert len(state.cart_items) == 1
        assert state._checkout_key == checkout_key

        async with session_factory() as session:
            saved = await session.get(Product, product_id)
            order_count = await session.scalar(select(func.count()).select_from(Order))
        assert saved is not None and saved.stock == 1
        assert order_count == 1

        # The second service call returns the original order (idempotent=True).
        await ShopState.confirm_checkout.fn(state)
        assert state._checkout_outcome_unknown is False
        assert state.cart_items == []
        assert state.last_order_number.startswith("O")
        assert state.last_order_total_display == "₱4.25"
        assert invalidations == [1]
        async with session_factory() as session:
            saved = await session.get(Product, product_id)
            order_count = await session.scalar(select(func.count()).select_from(Order))
        assert saved is not None and saved.stock == 1
        assert order_count == 1

    run(scenario())


def test_order_receipt_is_cleared_on_account_switch_and_logout(
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(auth_state_module, "SessionFactory", session_factory)
    monkeypatch.setattr(shop_state_module, "SessionFactory", session_factory)
    monkeypatch.setattr(auth_state_module.rx, "redirect", lambda route: route)

    async def scenario() -> None:
        async with session_factory.begin() as session:
            first_user = await create_account(
                session,
                username="receipt.first",
                password_hash=hash_password("Receipt First User Password!"),
            )
            second_user = await create_account(
                session,
                username="receipt.second",
                password_hash=hash_password("Receipt Second User Password!"),
            )
            await authenticate(
                session,
                identifier=first_user.username,
                password="Receipt First User Password!",
                client_token="receipt-shared-tab",
            )

        state = ShopState(_reflex_internal_init=True)
        state.rx_router_session = SessionData(client_token="receipt-shared-tab")
        await ShopState.load_shop.fn(state)
        state.last_order_number = "O-PRIVATE-TO-FIRST-USER"
        state.last_order_total_display = "₱999.99"
        state._cart_quantities = {42: 1}

        # Login can rebind a browser tab's persisted session to another account.
        async with session_factory.begin() as session:
            await authenticate(
                session,
                identifier=second_user.username,
                password="Receipt Second User Password!",
                client_token="receipt-shared-tab",
            )
        await ShopState.load_shop.fn(state)
        assert state.last_order_number == ""
        assert state.last_order_total_display == ""
        assert state._cart_quantities == {}

        state.last_order_number = "O-PRIVATE-TO-SECOND-USER"
        state.last_order_total_display = "₱1.00"
        await ShopState.logout.fn(state)
        assert state.last_order_number == ""
        assert state.last_order_total_display == ""

    run(scenario())
