"""Checkout transaction, idempotency, ownership, and stock-race tests."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any, TypeVar

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from inventory_order.models import Order, OrderItem, Product
from inventory_order.services.accounts import create_account
from inventory_order.services.checkout import (
    CheckoutError,
    CheckoutPriceChangedError,
    EmptyCartError,
    InsufficientStockError,
    ProductUnavailableError,
    create_order_from_cart,
)
from inventory_order.services.catalog import MAX_STORED_INTEGER, create_product
from inventory_order.services.orders import list_user_orders

ResultT = TypeVar("ResultT")


def run(coro: Coroutine[Any, Any, ResultT]) -> ResultT:
    return asyncio.run(coro)


async def _new_user(session: AsyncSession, username: str) -> int:
    account = await create_account(
        session,
        username=username,
        password_hash="test-only-not-a-login-hash",
    )
    return account.id


def test_multi_item_checkout_persists_snapshots_and_user_scoped_history(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        async with session_factory.begin() as session:
            buyer_id = await _new_user(session, "order.owner")
            other_user_id = await _new_user(session, "order.other")
            notebook = await create_product(
                session,
                sku="ORDER-NOTEBOOK",
                name="Notebook at purchase",
                price_centavos=12501,
                stock=8,
            )
            pen = await create_product(
                session,
                sku="ORDER-PEN",
                name="Pen at purchase",
                price_centavos=199,
                stock=6,
            )
            notebook_id, pen_id = notebook.id, pen.id

        receipt = await create_order_from_cart(
            session_factory,
            user_id=buyer_id,
            quantities={notebook_id: 2, pen_id: 3},
            expected_prices={notebook_id: 12501, pen_id: 199},
            checkout_key="multi-item-key-001",
        )
        assert receipt.user_id == buyer_id
        assert receipt.total_centavos == 25599
        assert receipt.order_number.startswith("O")
        assert len(receipt.order_number) == 32
        assert receipt.idempotent is False
        assert {(item.sku_snapshot, item.name_snapshot, item.quantity) for item in receipt.items} == {
            ("ORDER-NOTEBOOK", "Notebook at purchase", 2),
            ("ORDER-PEN", "Pen at purchase", 3),
        }

        async with session_factory.begin() as session:
            saved_notebook = await session.get(Product, notebook_id)
            saved_pen = await session.get(Product, pen_id)
            assert saved_notebook is not None and saved_notebook.stock == 6
            assert saved_pen is not None and saved_pen.stock == 3
            # Later product edits cannot rewrite historical line snapshots.
            saved_notebook.name = "Current notebook name"
            saved_notebook.price_centavos = 99999

        async with session_factory() as session:
            owner_history = await list_user_orders(session, user_id=buyer_id)
            other_history = await list_user_orders(session, user_id=other_user_id)
            persisted_order = await session.get(Order, receipt.order_id)
            persisted_lines = list(
                (
                    await session.scalars(
                        select(OrderItem).where(OrderItem.order_id == receipt.order_id)
                    )
                ).all()
            )
        assert len(owner_history) == 1
        assert owner_history[0].order_number == receipt.order_number
        assert owner_history[0].total_centavos == 25599
        assert next(item for item in owner_history[0].items if item.sku == "ORDER-NOTEBOOK").name == "Notebook at purchase"
        assert other_history == []
        assert persisted_order is not None and persisted_order.total_centavos == 25599
        assert len(persisted_lines) == 2

    run(scenario())


def test_checkout_failure_rolls_back_earlier_stock_and_creates_no_partial_order(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        async with session_factory.begin() as session:
            buyer_id = await _new_user(session, "order.rollback")
            first = await create_product(
                session,
                sku="ROLLBACK-A",
                name="Available first item",
                price_centavos=100,
                stock=3,
            )
            second = await create_product(
                session,
                sku="ROLLBACK-B",
                name="Short second item",
                price_centavos=200,
                stock=1,
            )
            first_id, second_id = first.id, second.id

        with pytest.raises(InsufficientStockError, match="Only 1 unit"):
            await create_order_from_cart(
                session_factory,
                user_id=buyer_id,
                quantities={first_id: 2, second_id: 2},
                expected_prices={first_id: 100, second_id: 200},
                checkout_key="rollback-key-001",
            )

        async with session_factory() as session:
            first_after = await session.get(Product, first_id)
            second_after = await session.get(Product, second_id)
            order_count = await session.scalar(select(func.count()).select_from(Order))
            item_count = await session.scalar(select(func.count()).select_from(OrderItem))
        assert first_after is not None and first_after.stock == 3
        assert second_after is not None and second_after.stock == 1
        assert order_count == 0
        assert item_count == 0

    run(scenario())


def test_price_change_on_later_line_rolls_back_prior_decrement(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        async with session_factory.begin() as session:
            buyer_id = await _new_user(session, "order.price-rollback")
            first = await create_product(
                session,
                sku="PRICE-ROLLBACK-A",
                name="First valid quote",
                price_centavos=100,
                stock=3,
            )
            second = await create_product(
                session,
                sku="PRICE-ROLLBACK-B",
                name="Second changed quote",
                price_centavos=200,
                stock=4,
            )
            first_id, second_id = first.id, second.id

        with pytest.raises(CheckoutPriceChangedError):
            await create_order_from_cart(
                session_factory,
                user_id=buyer_id,
                quantities={first_id: 2, second_id: 1},
                expected_prices={first_id: 100, second_id: 199},
                checkout_key="price-rollback-key",
            )

        async with session_factory() as session:
            first_after = await session.get(Product, first_id)
            second_after = await session.get(Product, second_id)
            order_count = await session.scalar(select(func.count()).select_from(Order))
        assert first_after is not None and first_after.stock == 3
        assert second_after is not None and second_after.stock == 4
        assert order_count == 0

    run(scenario())


def test_empty_cart_price_change_and_discontinued_product_are_rejected_atomically(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        async with session_factory.begin() as session:
            buyer_id = await _new_user(session, "order.validate")
            product = await create_product(
                session,
                sku="VALIDATE-001",
                name="Price check product",
                price_centavos=2500,
                stock=5,
            )
            product_id = product.id

        with pytest.raises(EmptyCartError):
            await create_order_from_cart(
                session_factory,
                user_id=buyer_id,
                quantities={},
                expected_prices={},
                checkout_key="empty-cart-key",
            )
        with pytest.raises(CheckoutPriceChangedError) as changed:
            await create_order_from_cart(
                session_factory,
                user_id=buyer_id,
                quantities={product_id: 2},
                expected_prices={product_id: 2499},
                checkout_key="price-change-key",
            )
        assert changed.value.current_price_centavos == 2500
        async with session_factory.begin() as session:
            saved = await session.get(Product, product_id)
            assert saved is not None
            assert saved.stock == 5
            saved.is_active = False
        with pytest.raises(ProductUnavailableError):
            await create_order_from_cart(
                session_factory,
                user_id=buyer_id,
                quantities={product_id: 2},
                expected_prices={product_id: 2500},
                checkout_key="discontinued-key",
            )
        async with session_factory() as session:
            assert await session.scalar(select(func.count()).select_from(Order)) == 0
            saved = await session.get(Product, product_id)
            assert saved is not None and saved.stock == 5

    run(scenario())


def test_two_users_racing_for_last_unit_create_exactly_one_order(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        async with session_factory.begin() as session:
            first_user = await _new_user(session, "race.buyer1")
            second_user = await _new_user(session, "race.buyer2")
            product = await create_product(
                session,
                sku="RACE-LAST-UNIT",
                name="Last available unit",
                price_centavos=899,
                stock=1,
            )
            product_id = product.id

        async def purchase(user_id: int, key: str) -> str:
            try:
                await create_order_from_cart(
                    session_factory,
                    user_id=user_id,
                    quantities={product_id: 1},
                    expected_prices={product_id: 899},
                    checkout_key=key,
                )
                return "success"
            except InsufficientStockError:
                return "insufficient"

        outcomes = await asyncio.gather(
            purchase(first_user, "race-attempt-1"),
            purchase(second_user, "race-attempt-2"),
        )
        assert sorted(outcomes) == ["insufficient", "success"]
        async with session_factory() as session:
            product_after = await session.get(Product, product_id)
            order_count = await session.scalar(select(func.count()).select_from(Order))
            item_count = await session.scalar(select(func.count()).select_from(OrderItem))
        assert product_after is not None and product_after.stock == 0
        assert order_count == 1
        assert item_count == 1

    run(scenario())


def test_repeated_checkout_key_is_idempotent_and_decrements_once(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        async with session_factory.begin() as session:
            buyer_id = await _new_user(session, "order.double")
            product = await create_product(
                session,
                sku="DOUBLE-SUBMIT",
                name="Only decremented once",
                price_centavos=1200,
                stock=7,
            )
            product_id = product.id

        async def submit():
            return await create_order_from_cart(
                session_factory,
                user_id=buyer_id,
                quantities={product_id: 2},
                expected_prices={product_id: 1200},
                checkout_key="same-idempotency-key",
            )

        first, retry = await asyncio.gather(submit(), submit())
        assert first.order_id == retry.order_id
        assert first.order_number == retry.order_number
        assert sorted((first.idempotent, retry.idempotent)) == [False, True]
        async with session_factory() as session:
            saved = await session.get(Product, product_id)
            order_count = await session.scalar(select(func.count()).select_from(Order))
            item_count = await session.scalar(select(func.count()).select_from(OrderItem))
        assert saved is not None and saved.stock == 5
        assert order_count == 1
        assert item_count == 1

    run(scenario())


def test_order_total_overflow_rolls_back_stock_and_order(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        async with session_factory.begin() as session:
            buyer_id = await _new_user(session, "order.amount-limit")
            product = await create_product(
                session,
                sku="MAX-AMOUNT",
                name="Maximum stored unit price",
                price_centavos=MAX_STORED_INTEGER,
                stock=2,
            )
            product_id = product.id

        with pytest.raises(CheckoutError, match="maximum supported amount"):
            await create_order_from_cart(
                session_factory,
                user_id=buyer_id,
                quantities={product_id: 2},
                expected_prices={product_id: MAX_STORED_INTEGER},
                checkout_key="maximum-order-amount-key",
            )

        async with session_factory() as session:
            saved = await session.get(Product, product_id)
            order_count = await session.scalar(select(func.count()).select_from(Order))
            item_count = await session.scalar(
                select(func.count()).select_from(OrderItem)
            )
        assert saved is not None and saved.stock == 2
        assert order_count == 0
        assert item_count == 0

    run(scenario())


def test_multi_item_total_overflow_rolls_back_all_decrements(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        async with session_factory.begin() as session:
            buyer_id = await _new_user(session, "order.aggregate-limit")
            first = await create_product(
                session,
                sku="MAX-AGGREGATE-A",
                name="Maximum total first item",
                price_centavos=MAX_STORED_INTEGER,
                stock=1,
            )
            second = await create_product(
                session,
                sku="MAX-AGGREGATE-B",
                name="Maximum total second item",
                price_centavos=1,
                stock=1,
            )
            first_id, second_id = first.id, second.id

        with pytest.raises(CheckoutError, match="maximum supported amount"):
            await create_order_from_cart(
                session_factory,
                user_id=buyer_id,
                quantities={first_id: 1, second_id: 1},
                expected_prices={
                    first_id: MAX_STORED_INTEGER,
                    second_id: 1,
                },
                checkout_key="maximum-aggregate-order-amount-key",
            )

        async with session_factory() as session:
            first_after = await session.get(Product, first_id)
            second_after = await session.get(Product, second_id)
            order_count = await session.scalar(select(func.count()).select_from(Order))
        assert first_after is not None and first_after.stock == 1
        assert second_after is not None and second_after.stock == 1
        assert order_count == 0

    run(scenario())
