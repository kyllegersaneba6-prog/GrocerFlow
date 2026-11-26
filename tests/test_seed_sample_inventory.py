"""Sample grocery seed is repeatable and preserves existing product edits."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any, TypeVar

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from inventory_order.models import Product
from inventory_order.scripts import seed_sample_inventory as seed_module
from inventory_order.services.catalog import create_product

ResultT = TypeVar("ResultT")


def run(coro: Coroutine[Any, Any, ResultT]) -> ResultT:
    return asyncio.run(coro)


def test_grocery_seed_adds_missing_products_without_overwriting_existing_rows(
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(seed_module, "SessionFactory", session_factory)

    async def scenario() -> None:
        async with session_factory.begin() as session:
            existing = await create_product(
                session,
                sku="SAMPLE-RICE-001",
                name="Admin-edited rice",
                price_centavos=12345,
                stock=9,
                category="Local pantry",
            )
            existing_id = existing.id

        assert await seed_module.seed_sample_inventory() == (2, 1)
        assert await seed_module.seed_sample_inventory() == (0, 3)

        async with session_factory() as session:
            products = list(
                (await session.scalars(select(Product).order_by(Product.sku))).all()
            )
        by_sku = {product.sku: product for product in products}
        assert set(by_sku) == {
            "SAMPLE-RICE-001",
            "SAMPLE-CANNED-002",
            "SAMPLE-WATER-003",
        }
        assert by_sku["SAMPLE-RICE-001"].id == existing_id
        assert by_sku["SAMPLE-RICE-001"].name == "Admin-edited rice"
        assert by_sku["SAMPLE-RICE-001"].stock == 9
        assert by_sku["SAMPLE-CANNED-002"].category == "Canned goods"
        assert by_sku["SAMPLE-WATER-003"].stock == 0

    run(scenario())
