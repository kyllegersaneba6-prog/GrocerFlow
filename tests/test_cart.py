"""User catalog, private cart, quantity validation, and exact-total tests."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any, TypeVar

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from reflex.istate.data import SessionData

from inventory_order.models import Product
from inventory_order.services.accounts import create_account
from inventory_order.services.authentication import authenticate, hash_password
from inventory_order.services.cart import (
    CartQuantityError,
    StockLimitError,
    build_cart_snapshot,
    ensure_within_stock,
    list_available_products,
    parse_quantity,
)
from inventory_order.services.catalog import (
    MAX_STORED_INTEGER,
    create_product,
    format_price,
)
from inventory_order.state import auth as auth_state_module
from inventory_order.state import shop as shop_state_module
from inventory_order.state.shop import ShopState

ResultT = TypeVar("ResultT")


def run(coro: Coroutine[Any, Any, ResultT]) -> ResultT:
    return asyncio.run(coro)


@pytest.mark.parametrize("value, expected", [("1", 1), (" 07 ", 7), ("500", 500)])
def test_quantity_parser_accepts_positive_whole_units(value: str, expected: int) -> None:
    assert parse_quantity(value) == expected


@pytest.mark.parametrize(
    "value",
    ["", "0", "-1", "1.5", "1e2", "two", "  ", "9" * 5000],
)
def test_quantity_parser_rejects_invalid_or_nonpositive_values(value: str) -> None:
    with pytest.raises(CartQuantityError):
        parse_quantity(value)


def test_quantity_boundaries_reject_below_one_and_above_live_stock() -> None:
    for invalid in (0, -1, True, 1.5):
        with pytest.raises(CartQuantityError):
            ensure_within_stock(invalid, available_stock=4)  # type: ignore[arg-type]
    with pytest.raises(StockLimitError, match="Only 4"):
        ensure_within_stock(5, available_stock=4)
    ensure_within_stock(4, available_stock=4)
    with pytest.raises(CartQuantityError):
        ensure_within_stock(MAX_STORED_INTEGER + 1, available_stock=MAX_STORED_INTEGER)


def test_price_formatter_never_uses_float_rounding() -> None:
    assert format_price(1) == "₱0.01"
    assert format_price(1005) == "₱10.05"
    assert format_price(123456789) == "₱1,234,567.89"


def test_catalog_and_cart_snapshot_use_only_available_database_products(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        async with session_factory.begin() as session:
            first = await create_product(
                session,
                sku="CENTAVO-1",
                name="Centavo item",
                price_centavos=12501,
                stock=4,
            )
            second = await create_product(
                session,
                sku="CENTAVO-2",
                name="Another item",
                price_centavos=3501,
                stock=5,
            )
            unavailable = await create_product(
                session,
                sku="OUT-OF-STOCK",
                name="Sold out",
                price_centavos=999,
                stock=0,
            )
            archived = await create_product(
                session,
                sku="ARCHIVED",
                name="Archived product",
                price_centavos=100,
                stock=8,
            )
            archived.is_active = False
            first_id, second_id = first.id, second.id
            unavailable_id, archived_id = unavailable.id, archived.id

        async with session_factory() as session:
            listed = await list_available_products(session)
            assert {product.sku for product in listed} == {"CENTAVO-1", "CENTAVO-2"}
            snapshot = await build_cart_snapshot(
                session,
                {first_id: 3, second_id: 2, unavailable_id: 1, archived_id: 2},
            )

        # 12,501 × 3 + 3,501 × 2 = 44,505 centavos, exactly ₱445.05.
        assert snapshot.subtotal_centavos == 44505
        assert format_price(snapshot.subtotal_centavos) == "₱445.05"
        assert {line.product_id for line in snapshot.lines} == {first_id, second_id}
        assert snapshot.normalized_quantities == {first_id: 3, second_id: 2}
        assert len(snapshot.adjustments) == 2

        # Stock and price remain sourced from the database, never a prior browser row.
        async with session_factory.begin() as session:
            saved = await session.get(Product, first_id)
            assert saved is not None
            saved.price_centavos = 1
            saved.stock = 2
        async with session_factory() as session:
            refreshed = await build_cart_snapshot(session, {first_id: 3})
        assert refreshed.subtotal_centavos == 2
        assert refreshed.normalized_quantities == {first_id: 2}
        assert "reduced to 2" in refreshed.adjustments[0].message

    run(scenario())


def test_shop_events_update_cart_per_user_and_reject_other_roles(
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(auth_state_module, "SessionFactory", session_factory)
    monkeypatch.setattr(shop_state_module, "SessionFactory", session_factory)
    monkeypatch.setattr(auth_state_module.rx, "redirect", lambda route: route)

    async def scenario() -> None:
        async with session_factory.begin() as session:
            buyer_one = await create_account(
                session,
                username="buyer.one",
                password_hash=hash_password("Buyer One Password!"),
            )
            buyer_two = await create_account(
                session,
                username="buyer.two",
                password_hash=hash_password("Buyer Two Password!"),
            )
            admin = await create_account(
                session,
                username="shop.admin",
                password_hash=hash_password("Shop Admin Password!"),
                role="admin",
            )
            product = await create_product(
                session,
                sku="STATE-CART",
                name="Reactive product",
                price_centavos=12501,
                stock=4,
            )
            product_id = product.id
            for account, token, password in (
                (buyer_one, "shop-user-one", "Buyer One Password!"),
                (buyer_two, "shop-user-two", "Buyer Two Password!"),
                (admin, "shop-admin", "Shop Admin Password!"),
            ):
                await authenticate(
                    session,
                    identifier=account.username,
                    password=password,
                    client_token=token,
                )

        first = ShopState(_reflex_internal_init=True)
        first.rx_router_session = SessionData(client_token="shop-user-one")
        second = ShopState(_reflex_internal_init=True)
        second.rx_router_session = SessionData(client_token="shop-user-two")
        admin_state = ShopState(_reflex_internal_init=True)
        admin_state.rx_router_session = SessionData(client_token="shop-admin")
        anonymous = ShopState(_reflex_internal_init=True)
        anonymous.rx_router_session = SessionData(client_token="anonymous-shop")

        await ShopState.load_shop.fn(first)
        await ShopState.load_shop.fn(second)
        assert [item.product_id for item in first.catalog_products] == [product_id]
        assert first.cart_items == []
        assert first.cart_total_display == "₱0.00"

        await ShopState.add_to_cart.fn(first, product_id)
        assert len(first.cart_items) == 1
        assert first.cart_items[0].quantity == 1
        assert first.cart_items[0].price_display == "₱125.01"
        assert first.cart_subtotal_centavos == 12501
        assert first.cart_total_display == "₱125.01"
        assert first.notice_kind == "success"
        await ShopState.decrease_quantity.fn(first, product_id)
        assert first.cart_items[0].quantity == 1
        assert "cannot go below 1" in first.notice
        assert second.cart_items == []  # Independent Reflex client token.
        assert second.cart_total_display == "₱0.00"

        await ShopState.increase_quantity.fn(first, product_id)
        await ShopState.increase_quantity.fn(first, product_id)
        assert first.cart_items[0].quantity == 3
        assert first.cart_subtotal_centavos == 37503
        assert first.cart_total_display == "₱375.03"

        await ShopState.begin_quantity_edit.fn(first, product_id)
        await ShopState.set_quantity_draft.fn(first, "4")
        await ShopState.save_quantity_edit.fn(first)
        assert first.cart_items[0].quantity == 4
        assert first.cart_subtotal_centavos == 50004
        assert first.cart_total_display == "₱500.04"
        await ShopState.increase_quantity.fn(first, product_id)
        assert first.cart_items[0].quantity == 4
        assert "Only 4" in first.notice

        await ShopState.begin_quantity_edit.fn(first, product_id)
        await ShopState.set_quantity_draft.fn(first, "5")
        await ShopState.save_quantity_edit.fn(first)
        assert first.quantity_error == "Only 4 unit(s) are currently available."
        assert first.cart_items[0].quantity == 4
        await ShopState.set_quantity_draft.fn(first, "0")
        await ShopState.save_quantity_edit.fn(first)
        assert first.cart_items[0].quantity == 4

        # A second account cannot mutate the first account's private cart.
        await ShopState.increase_quantity.fn(second, product_id)
        assert second.cart_items == []
        assert "not in your cart" in second.notice
        assert first.cart_items[0].quantity == 4
        await ShopState.add_to_cart.fn(second, product_id)
        assert len(second.cart_items) == 1
        assert second.cart_items[0].quantity == 1
        assert first.cart_items[0].quantity == 4

        # Search is reactive server state and does not alter totals.
        await ShopState.set_catalog_search.fn(first, "does not match")
        assert first.filtered_catalog == []
        assert first.cart_subtotal_centavos == 50004

        # Admin and anonymous direct calls are denied before product/cart access.
        admin_state.catalog_products = list(first.catalog_products)
        admin_redirect = await ShopState.load_shop.fn(admin_state)
        assert admin_redirect == "/admin"
        assert admin_state.catalog_products == []
        add_redirect = await ShopState.add_to_cart.fn(admin_state, product_id)
        assert add_redirect == "/admin"
        anonymous_redirect = await ShopState.load_shop.fn(anonymous)
        assert anonymous_redirect == "/login"
        assert anonymous.catalog_products == []
        assert await ShopState.add_to_cart.fn(anonymous, product_id) == "/login"

        # An Admin archive is reflected when the User refreshes; cart row disappears.
        async with session_factory.begin() as session:
            saved = await session.get(Product, product_id)
            assert saved is not None
            saved.is_active = False
        await ShopState.refresh_shop.fn(first)
        assert first.catalog_products == []
        assert first.cart_items == []
        assert first.cart_subtotal_centavos == 0
        assert "no longer available" in first.notice

        # Removing and clearing update the reactive state immediately as well.
        async with session_factory.begin() as session:
            replacement = await create_product(
                session,
                sku="STATE-CART-2",
                name="Second reactive product",
                price_centavos=199,
                stock=2,
            )
            replacement_id = replacement.id
        await ShopState.refresh_shop.fn(first)
        await ShopState.add_to_cart.fn(first, replacement_id)
        await ShopState.remove_from_cart.fn(first, replacement_id)
        assert first.cart_items == []
        await ShopState.add_to_cart.fn(first, replacement_id)
        await ShopState.clear_cart.fn(first)
        assert first.cart_items == []
        assert first.cart_total_display == "₱0.00"

        await ShopState.logout.fn(first)
        assert first.cart_items == []
        assert first._cart_quantities == {}
        async with session_factory() as session:
            persisted_product = await session.get(Product, replacement_id)
            assert persisted_product is not None
            assert persisted_product.stock == 2  # Cart actions never perform checkout.
            assert await session.scalar(select(Product.id)) is not None

    run(scenario())

