"""Admin inventory CRUD, stock, archive, and state integration tests."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any, TypeVar

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from reflex.istate.data import SessionData

from inventory_order.models import Order, OrderItem, Product
from inventory_order.services.accounts import create_account
from inventory_order.services.catalog import (
    DuplicateSKUError,
    MAX_STORED_INTEGER,
    ProductRemoval,
    ProductValidationError,
    StockStatus,
    create_product,
    list_products,
    parse_nonnegative_integer,
    parse_price_to_centavos,
    remove_product,
    set_product_stock,
    stock_status,
    update_product,
)
from inventory_order.services.authentication import authenticate, hash_password
from inventory_order.state import auth as auth_state_module
from inventory_order.state import inventory as inventory_state_module
from inventory_order.state.inventory import InventoryState

ResultT = TypeVar("ResultT")


def run(coro: Coroutine[Any, Any, ResultT]) -> ResultT:
    return asyncio.run(coro)


def test_php_price_parser_uses_exact_centavos_and_rejects_invalid_amounts() -> None:
    assert parse_price_to_centavos("0") == 0
    assert parse_price_to_centavos("12.5") == 1250
    assert parse_price_to_centavos("1,234.56".replace(",", "")) == 123456
    assert parse_price_to_centavos("92233720368547758.07") == MAX_STORED_INTEGER
    assert parse_nonnegative_integer(
        str(MAX_STORED_INTEGER), field_name="Stock"
    ) == MAX_STORED_INTEGER
    for invalid in (
        "",
        "-1.00",
        "1.005",
        "NaN",
        "Infinity",
        "not-a-price",
        str(MAX_STORED_INTEGER + 1),
        "9" * 65,
    ):
        with pytest.raises(ProductValidationError):
            parse_price_to_centavos(invalid)
    for invalid in (
        "",
        "-1",
        "1.0",
        "1.5",
        "one",
        str(MAX_STORED_INTEGER + 1),
        "9" * 5000,
    ):
        with pytest.raises(ProductValidationError):
            parse_nonnegative_integer(invalid, field_name="Stock")


@pytest.mark.parametrize(
    ("stock", "expected"),
    [
        (0, StockStatus.OUT_OF_STOCK),
        (1, StockStatus.LOW_STOCK),
        (5, StockStatus.LOW_STOCK),
        (6, StockStatus.NORMAL),
        (99, StockStatus.NORMAL),
        (100, StockStatus.OVER_STOCK),
    ],
)
def test_stock_status_default_boundaries(stock: int, expected: StockStatus) -> None:
    assert stock_status(stock, low_stock_threshold=5, over_stock_threshold=100) == expected


def test_stock_status_uses_product_thresholds() -> None:
    assert stock_status(2, low_stock_threshold=2, over_stock_threshold=10) == StockStatus.LOW_STOCK
    assert stock_status(3, low_stock_threshold=2, over_stock_threshold=10) == StockStatus.NORMAL
    assert stock_status(10, low_stock_threshold=2, over_stock_threshold=10) == StockStatus.OVER_STOCK
    with pytest.raises(ProductValidationError):
        stock_status(-1, low_stock_threshold=2, over_stock_threshold=10)


def test_inventory_create_list_update_stock_and_remove_persist(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        async with session_factory.begin() as session:
            product = await create_product(
                session,
                sku=" notebook-001 ",
                name="Notebook",
                price_centavos=12500,
                stock=10,
                description="Ruled paper",
                category="School supplies",
            )
            product_id = product.id
            assert product.sku == "NOTEBOOK-001"
            assert product.low_stock_threshold == 5
            assert product.over_stock_threshold == 100

        async with session_factory() as session:
            listed = await list_products(session, include_inactive=True)
            assert [(item.id, item.sku) for item in listed] == [(product_id, "NOTEBOOK-001")]

        async with session_factory.begin() as session:
            updated = await update_product(
                session,
                product_id=product_id,
                sku=" notebook-001 ",
                name="Large Notebook",
                price_centavos=1799,
                stock=8,
                description="Updated description",
                category="Stationery",
                low_stock_threshold=2,
                over_stock_threshold=20,
                is_active=True,
            )
            assert updated.name == "Large Notebook"
            assert updated.price_centavos == 1799
            assert updated.category == "Stationery"

        async with session_factory.begin() as session:
            await update_product(
                session,
                product_id=product_id,
                sku="NOTEBOOK-001",
                name="Large Notebook",
                price_centavos=1799,
                stock=8,
                description="Updated description",
                category="Stationery",
                low_stock_threshold=2,
                over_stock_threshold=20,
                is_active=False,
            )
        async with session_factory() as session:
            assert await list_products(session) == []
            inactive = await list_products(session, include_inactive=True)
            assert len(inactive) == 1
            assert inactive[0].is_active is False

        async with session_factory.begin() as session:
            await set_product_stock(session, product_id=product_id, stock=0)
        async with session_factory() as session:
            saved = await session.get(Product, product_id)
            assert saved is not None
            assert saved.stock == 0
            assert stock_status(saved.stock, saved.low_stock_threshold, saved.over_stock_threshold) == StockStatus.OUT_OF_STOCK

        async with session_factory.begin() as session:
            result = await remove_product(session, product_id=product_id)
            assert result == ProductRemoval.DELETED
        async with session_factory() as session:
            assert await session.get(Product, product_id) is None

    run(scenario())


def test_duplicate_sku_and_invalid_price_stock_or_thresholds_are_rejected(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        async with session_factory.begin() as session:
            await create_product(
                session,
                sku="PENCIL-001",
                name="Pencil",
                price_centavos=100,
                stock=1,
            )
            with pytest.raises(DuplicateSKUError):
                await create_product(
                    session,
                    sku=" pencil-001 ",
                    name="Duplicate",
                    price_centavos=100,
                    stock=1,
                )
            with pytest.raises(ProductValidationError):
                await create_product(
                    session,
                    sku="BAD-PRICE",
                    name="Invalid price",
                    price_centavos=-1,
                    stock=1,
                )
            with pytest.raises(ProductValidationError):
                await create_product(
                    session,
                    sku="BAD-STOCK",
                    name="Invalid stock",
                    price_centavos=100,
                    stock=-1,
                )
            with pytest.raises(ProductValidationError):
                await create_product(
                    session,
                    sku="PRICE-OVERFLOW",
                    name="Price exceeds SQLite range",
                    price_centavos=MAX_STORED_INTEGER + 1,
                    stock=1,
                )
            with pytest.raises(ProductValidationError):
                await create_product(
                    session,
                    sku="STOCK-OVERFLOW",
                    name="Stock exceeds SQLite range",
                    price_centavos=100,
                    stock=MAX_STORED_INTEGER + 1,
                )
            with pytest.raises(ProductValidationError):
                await create_product(
                    session,
                    sku="BAD-THRESHOLD",
                    name="Invalid threshold",
                    price_centavos=100,
                    stock=1,
                    low_stock_threshold=10,
                    over_stock_threshold=10,
                )

    run(scenario())


def test_duplicate_sku_is_rejected_when_editing_another_product(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        async with session_factory.begin() as session:
            first = await create_product(
                session,
                sku="ITEM-001",
                name="Item one",
                price_centavos=100,
                stock=2,
            )
            second = await create_product(
                session,
                sku="ITEM-002",
                name="Item two",
                price_centavos=200,
                stock=3,
            )
            second_id = second.id
            with pytest.raises(DuplicateSKUError):
                await update_product(
                    session,
                    product_id=second_id,
                    sku=first.sku,
                    name="Item two",
                    price_centavos=200,
                    stock=3,
                )

    run(scenario())


def test_remove_archives_product_referenced_by_order_history(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        async with session_factory.begin() as session:
            user = await create_account(
                session,
                username="buyer.inventory",
                password_hash="test-only-placeholder-hash",
            )
            product = await create_product(
                session,
                sku="HIST-001",
                name="Historical product",
                price_centavos=450,
                stock=0,
            )
            order = Order(
                user_id=user.id,
                order_number="HIST-ORDER-1",
                total_centavos=450,
                checkout_key="history-checkout-key-1",
            )
            session.add(order)
            await session.flush()
            session.add(
                OrderItem(
                    order_id=order.id,
                    product_id=product.id,
                    sku_snapshot=product.sku,
                    name_snapshot=product.name,
                    unit_price_centavos=450,
                    quantity=1,
                    line_total_centavos=450,
                )
            )
            product_id = product.id
            await session.flush()

        async with session_factory.begin() as session:
            result = await remove_product(session, product_id=product_id)
            assert result == ProductRemoval.ARCHIVED

        async with session_factory() as session:
            archived = await session.get(Product, product_id)
            items = list((await session.scalars(select(OrderItem))).all())
            assert archived is not None
            assert archived.is_active is False
            assert len(items) == 1
            assert items[0].name_snapshot == "Historical product"
            assert await list_products(session) == []
            assert [item.id for item in await list_products(session, include_inactive=True)] == [product_id]

    run(scenario())


def test_admin_inventory_events_update_ui_state_and_reject_user_direct_calls(
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(auth_state_module, "SessionFactory", session_factory)
    monkeypatch.setattr(inventory_state_module, "SessionFactory", session_factory)
    monkeypatch.setattr(auth_state_module.rx, "redirect", lambda route: route)

    class FeedStub:
        async def _link_admin_client(self) -> bool:
            return True

    async def get_feed(self, state_cls: type[object]) -> FeedStub:
        return FeedStub()

    monkeypatch.setattr(InventoryState, "get_state", get_feed)

    async def scenario() -> None:
        async with session_factory.begin() as session:
            admin = await create_account(
                session,
                username="admin.inventory",
                password_hash=hash_password("Admin Inventory Password!"),
                role="admin",
            )
            user = await create_account(
                session,
                username="user.inventory",
                password_hash=hash_password("User Inventory Password!"),
                role="user",
            )
            product = await create_product(
                session,
                sku="STATE-001",
                name="State product",
                price_centavos=1999,
                stock=6,
            )
            product_id = product.id
            await authenticate(
                session,
                identifier=admin.username,
                password="Admin Inventory Password!",
                client_token="admin-inventory-token",
            )
            await authenticate(
                session,
                identifier=user.username,
                password="User Inventory Password!",
                client_token="user-inventory-token",
            )

        state = InventoryState(_reflex_internal_init=True)
        state.rx_router_session = SessionData(client_token="admin-inventory-token")
        await InventoryState.load_inventory.fn(state)
        assert len(state.products) == 1
        assert state.products[0].price_display == "₱19.99"
        assert state.products[0].stock_status == "normal"

        await InventoryState.begin_create.fn(state)
        await InventoryState.set_form_sku.fn(state, "NEW-STATE-001")
        await InventoryState.set_form_name.fn(state, "Created by inventory event")
        await InventoryState.set_form_price.fn(state, "12.34")
        await InventoryState.set_form_stock.fn(state, "0")
        await InventoryState.set_form_category.fn(state, "Demo")
        await InventoryState.save_product.fn(state)
        created_row = next(row for row in state.products if row.sku == "NEW-STATE-001")
        assert created_row.price_display == "₱12.34"
        assert created_row.category == "Demo"
        assert created_row.stock_status == "out_of_stock"

        await InventoryState.set_search_query.fn(state, "no match")
        assert state.filtered_products == []
        await InventoryState.set_search_query.fn(state, "state")
        await InventoryState.set_status_filter.fn(state, "normal")
        assert len(state.filtered_products) == 1

        await InventoryState.begin_stock_change.fn(state, product_id)
        assert state.stock_new_value == "6"
        await InventoryState.set_stock_new_value.fn(state, "5")
        await InventoryState.set_stock_reason.fn(state, "Physical count correction")
        await InventoryState.save_stock_change.fn(state)
        updated_row = next(row for row in state.products if row.id == product_id)
        assert updated_row.stock == 5
        assert updated_row.stock_status == "low_stock"
        assert state.filtered_products == []
        await InventoryState.set_status_filter.fn(state, "all")

        await InventoryState.edit_product.fn(state, product_id)
        assert state.form_name == "State product"
        await InventoryState.set_form_name.fn(state, "Renamed product")
        await InventoryState.set_form_price.fn(state, "20.25")
        await InventoryState.set_form_category.fn(state, "Pantry")
        await InventoryState.save_product.fn(state)
        updated_row = next(row for row in state.products if row.id == product_id)
        assert updated_row.name == "Renamed product"
        assert updated_row.price_display == "₱20.25"
        assert updated_row.category == "Pantry"

        # Client-side input state is never sufficient to authorize a write.
        user_state = InventoryState(_reflex_internal_init=True)
        user_state.rx_router_session = SessionData(client_token="user-inventory-token")
        user_state.products = list(state.products)
        inventory_redirect = await InventoryState.load_inventory.fn(user_state)
        assert inventory_redirect == "/user"
        assert user_state.products == []
        user_state.form_sku = "FORGED-001"
        user_state.form_name = "Forged product"
        user_state.form_price_php = "1.00"
        user_state.form_stock = "1"
        user_state.form_sku = ""
        await InventoryState.set_form_sku.fn(user_state, "FORGED-001")
        assert user_state.form_sku == ""
        user_state.form_sku = "FORGED-001"
        user_redirect = await InventoryState.save_product.fn(user_state)
        assert user_redirect == "/user"
        assert user_state.products == []
        async with session_factory() as session:
            assert await session.scalar(
                select(Product.id).where(Product.sku == "FORGED-001")
            ) is None

        user_state.stock_product_id = product_id
        user_state.stock_new_value = "999"
        stock_redirect = await InventoryState.save_stock_change.fn(user_state)
        assert stock_redirect == "/user"
        async with session_factory() as session:
            saved = await session.get(Product, product_id)
            assert saved is not None
            assert saved.stock == 5

        user_state.editing_product_id = product_id
        user_state.form_name = "Unauthorized edit"
        update_redirect = await InventoryState.save_product.fn(user_state)
        assert update_redirect == "/user"
        await InventoryState.edit_product.fn(user_state, product_id)
        assert user_state.product_form_open is False
        async with session_factory() as session:
            saved = await session.get(Product, product_id)
            assert saved is not None
            assert saved.name == "Renamed product"

        # An unauthenticated or regular user cannot execute a remove event directly.
        remove_redirect = await InventoryState.confirm_remove.fn(user_state, product_id)
        assert remove_redirect == "/user"
        async with session_factory() as session:
            saved = await session.get(Product, product_id)
            assert saved is not None
            assert saved.name == "Renamed product"

        await InventoryState.confirm_remove.fn(state, created_row.id)
        assert all(row.id != created_row.id for row in state.products)
        async with session_factory() as session:
            assert await session.get(Product, created_row.id) is None

        logout_redirect = await InventoryState.logout.fn(state)
        assert logout_redirect == "/login"
        assert state.products == []
        assert state.auth_status == "anonymous"

    run(scenario())
