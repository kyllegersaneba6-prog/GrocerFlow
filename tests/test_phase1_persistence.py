"""Phase 1 schema, validation, and persistence acceptance tests."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any, TypeVar

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from inventory_order.models import Order, OrderItem, Product, User
from inventory_order.services.accounts import (
    AccountValidationError,
    create_account,
)
from inventory_order.services.catalog import (
    DuplicateSKUError,
    ProductValidationError,
    create_product,
    list_products,
)

ResultT = TypeVar("ResultT")


def run(coro: Coroutine[Any, Any, ResultT]) -> ResultT:
    """Run a test coroutine without requiring an additional pytest plugin."""
    return asyncio.run(coro)


async def add_product(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    sku: str = "BOOK-001",
    name: str = "Notebook",
    price_centavos: int = 12500,
    stock: int = 12,
) -> Product:
    async with session_factory.begin() as session:
        return await create_product(
            session,
            sku=sku,
            name=name,
            price_centavos=price_centavos,
            stock=stock,
        )


def test_product_create_and_list_are_persistent(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        created = await add_product(session_factory, sku=" book-001 ")
        assert created.sku == "BOOK-001"
        assert created.price_centavos == 12500
        assert created.stock == 12

        async with session_factory() as session:
            products = await list_products(session)
            assert [(product.sku, product.name) for product in products] == [
                ("BOOK-001", "Notebook")
            ]

    run(scenario())


def test_catalog_validates_and_rejects_duplicate_skus(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        async with session_factory.begin() as session:
            with pytest.raises(ProductValidationError):
                await create_product(
                    session,
                    sku="bad sku",
                    name="Notebook",
                    price_centavos=100,
                    stock=1,
                )
            with pytest.raises(ProductValidationError):
                await create_product(
                    session,
                    sku="BOOK-002",
                    name="Notebook",
                    price_centavos=100,
                    stock=-1,
                )
            with pytest.raises(ProductValidationError):
                await create_product(
                    session,
                    sku="BOOK-003",
                    name="Notebook",
                    price_centavos=1.5,  # type: ignore[arg-type]
                    stock=1,
                )
            await create_product(
                session,
                sku="BOOK-001",
                name="Notebook",
                price_centavos=100,
                stock=1,
            )
            with pytest.raises(DuplicateSKUError):
                await create_product(
                    session,
                    sku=" book-001 ",
                    name="Duplicate notebook",
                    price_centavos=100,
                    stock=1,
                )

    run(scenario())


def test_account_service_normalizes_identity_and_validates_role(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        async with session_factory.begin() as session:
            account = await create_account(
                session,
                username=" Demo.User ",
                email=" DEMO@example.test ",
                password_hash="test-only-placeholder-hash",
                role="admin",
            )
            assert account.username == "demo.user"
            assert account.email == "demo@example.test"
            assert account.role == "admin"
            assert account.password_hash == "test-only-placeholder-hash"

        async with session_factory() as session:
            saved = await session.scalar(
                select(User).where(User.username == "demo.user")
            )
            assert saved is not None
            assert saved.password_hash == "test-only-placeholder-hash"

            with pytest.raises(AccountValidationError):
                await create_account(
                    session,
                    username="valid.user",
                    password_hash="must-not-be-blank",
                    role="superuser",
                )

    run(scenario())


def test_schema_persists_order_item_snapshots(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        async with session_factory.begin() as session:
            user = await create_account(
                session,
                username="buyer.one",
                password_hash="test-only-placeholder-hash",
                role="user",
            )
            product = await create_product(
                session,
                sku="PEN-001",
                name="Blue Pen",
                price_centavos=3500,
                stock=5,
            )
            await session.flush()
            order = Order(
                user_id=user.id,
                order_number="TEST-0001",
                total_centavos=7000,
                checkout_key="test-checkout-key-0001",
            )
            session.add(order)
            await session.flush()
            item = OrderItem(
                order_id=order.id,
                product_id=product.id,
                sku_snapshot=product.sku,
                name_snapshot=product.name,
                unit_price_centavos=product.price_centavos,
                quantity=2,
                line_total_centavos=7000,
            )
            session.add(item)
            await session.flush()
            item_id = item.id

            product.name = "Updated Pen Name"
            product.price_centavos = 4000

        async with session_factory() as session:
            saved_order = await session.scalar(
                select(Order).where(Order.order_number == "TEST-0001")
            )
            saved_item = await session.get(OrderItem, item_id)
            assert saved_order is not None
            assert saved_order.total_centavos == 7000
            assert saved_item is not None
            assert saved_item.sku_snapshot == "PEN-001"
            assert saved_item.name_snapshot == "Blue Pen"
            assert saved_item.unit_price_centavos == 3500
            assert saved_item.line_total_centavos == 7000

    run(scenario())


def test_database_constraints_reject_negative_stock(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        async with session_factory() as session:
            session.add(
                Product(
                    sku="INVALID-001",
                    name="Invalid product",
                    price_centavos=100,
                    stock=-1,
                )
            )
            with pytest.raises(IntegrityError):
                await session.commit()
            await session.rollback()

    run(scenario())
