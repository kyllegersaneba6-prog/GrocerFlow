"""Insert clearly labeled sample inventory without creating any accounts."""

from __future__ import annotations

import asyncio

from sqlalchemy import select

from inventory_order.db import SessionFactory, engine
from inventory_order.models import Product
from inventory_order.services.catalog import create_product


SAMPLE_INVENTORY: tuple[dict[str, str | int], ...] = (
    {
        "sku": "SAMPLE-RICE-001",
        "name": "Sample Rice Pack",
        "description": "Sample seed item: one sealed rice pack; stock is counted in whole packs.",
        "category": "Pantry staples",
        "price_centavos": 32500,
        "stock": 24,
    },
    {
        "sku": "SAMPLE-CANNED-002",
        "name": "Sample Canned Beans",
        "description": "Sample seed item; stock is counted in whole cans.",
        "category": "Canned goods",
        "price_centavos": 6500,
        "stock": 7,
    },
    {
        "sku": "SAMPLE-WATER-003",
        "name": "Sample Bottled Water",
        "description": (
            "Sample seed item; temporarily unavailable to demonstrate out-of-stock status."
        ),
        "category": "Beverages",
        "price_centavos": 2500,
        "stock": 0,
    },
)


async def seed_sample_inventory() -> tuple[int, int]:
    """Insert missing sample SKUs and return (inserted, already_present)."""
    inserted = 0
    already_present = 0
    async with SessionFactory.begin() as session:
        for sample in SAMPLE_INVENTORY:
            sku = str(sample["sku"])
            existing_id = await session.scalar(
                select(Product.id).where(Product.sku == sku)
            )
            if existing_id is not None:
                already_present += 1
                continue
            await create_product(
                session,
                sku=sku,
                name=str(sample["name"]),
                description=str(sample["description"]),
                category=str(sample["category"]),
                price_centavos=int(sample["price_centavos"]),
                stock=int(sample["stock"]),
            )
            inserted += 1
    return inserted, already_present


async def main() -> None:
    inserted, already_present = await seed_sample_inventory()
    print(
        "Sample inventory seed complete: "
        f"{inserted} inserted, {already_present} already present."
    )
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
