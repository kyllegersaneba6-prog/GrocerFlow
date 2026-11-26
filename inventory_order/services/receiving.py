"""Supplier directory and atomic supplier stock receiving workflows."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Mapping

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from inventory_order.models import (
    Product,
    StockReceipt,
    StockReceiptItem,
    Supplier,
)
from inventory_order.models.base import utc_now_naive
from inventory_order.services.catalog import MAX_STORED_INTEGER
from inventory_order.services.stock_history import record_stock_movement


class SupplierValidationError(ValueError):
    """Raised when a supplier record contains invalid fields."""


class SupplierNotFoundError(LookupError):
    """Raised when an operation references a missing or inactive supplier."""


class ReceivingValidationError(ValueError):
    """Raised when a receiving record or its item quantities are invalid."""


class ReceivingProductUnavailableError(LookupError):
    """Raised when a receipt references a missing or archived product."""


class StockCapacityExceededError(ValueError):
    """Raised when receiving stock would overflow the supported inventory range."""


@dataclass(frozen=True, slots=True)
class ReceiptRecord:
    """Read-only receipt summary for the Admin receiving page."""

    receipt_number: str
    supplier_name: str
    reference_number: str
    received_by: str
    received_at: datetime
    notes: str
    items_summary: str


def _optional_text(value: str | None, *, field: str, max_length: int) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise SupplierValidationError(f"{field} must be text.")
    normalized = re.sub(r"\s+", " ", value).strip()
    if len(normalized) > max_length:
        raise SupplierValidationError(f"{field} cannot exceed {max_length} characters.")
    return normalized or None


async def create_supplier(
    session: AsyncSession,
    *,
    name: str,
    contact_name: str = "",
    email: str = "",
    phone: str = "",
    notes: str = "",
) -> Supplier:
    """Validate and stage a supplier insert; transaction ownership stays with caller."""
    if not isinstance(name, str):
        raise SupplierValidationError("Supplier name must be text.")
    normalized_name = re.sub(r"\s+", " ", name).strip()
    if not normalized_name or len(normalized_name) > 120:
        raise SupplierValidationError("Supplier name must contain 1–120 characters.")
    name_key = normalized_name.casefold()
    if len(name_key) > 120:
        raise SupplierValidationError("Supplier name is too long after normalization.")
    if await session.scalar(select(Supplier.id).where(Supplier.name_key == name_key)):
        raise SupplierValidationError("A supplier with that name already exists.")

    supplier = Supplier(
        name=normalized_name,
        name_key=name_key,
        contact_name=_optional_text(contact_name, field="Contact name", max_length=120),
        email=_optional_text(email, field="Email", max_length=255),
        phone=_optional_text(phone, field="Phone", max_length=40),
        notes=_optional_text(notes, field="Notes", max_length=2000),
    )
    session.add(supplier)
    await session.flush()
    return supplier


async def set_supplier_active(
    session: AsyncSession,
    *,
    supplier_id: int,
    is_active: bool,
) -> Supplier:
    """Activate/deactivate a supplier while preserving its historical receipts."""
    if isinstance(supplier_id, bool) or not isinstance(supplier_id, int) or supplier_id < 1:
        raise SupplierValidationError("Choose a valid supplier.")
    if not isinstance(is_active, bool):
        raise SupplierValidationError("Supplier status must be active or inactive.")
    supplier = await session.get(Supplier, supplier_id)
    if supplier is None:
        raise SupplierNotFoundError("Supplier no longer exists.")
    supplier.is_active = is_active
    await session.flush()
    return supplier


async def list_suppliers(
    session: AsyncSession,
    *,
    include_inactive: bool = True,
) -> list[Supplier]:
    """Return suppliers by name, excluding inactive entries when requested."""
    statement = select(Supplier).order_by(Supplier.name)
    if not include_inactive:
        statement = statement.where(Supplier.is_active.is_(True))
    result = await session.scalars(statement)
    return list(result.all())


def _receipt_number() -> str:
    return f"R{uuid.uuid4().hex[:31].upper()}"


async def create_stock_receipt(
    session: AsyncSession,
    *,
    supplier_id: int,
    quantities: Mapping[int, int],
    actor_user_id: int,
    actor_username: str,
    reference_number: str = "",
    notes: str = "",
) -> StockReceipt:
    """Create a multi-item supplier receipt and add all stock in one transaction.

    The caller owns the transaction and must commit only after this function
    returns. Product stock updates, receipt snapshots, and stock audit rows are
    staged together, so any invalid line rolls the full delivery back.
    """
    if isinstance(supplier_id, bool) or not isinstance(supplier_id, int) or supplier_id < 1:
        raise ReceivingValidationError("Choose a valid supplier.")
    if isinstance(actor_user_id, bool) or not isinstance(actor_user_id, int) or actor_user_id < 1:
        raise ReceivingValidationError("The account recording this delivery is invalid.")
    if not isinstance(actor_username, str) or not actor_username.strip() or len(actor_username) > 64:
        raise ReceivingValidationError("The account recording this delivery is invalid.")
    if not isinstance(quantities, Mapping) or not quantities:
        raise ReceivingValidationError("Add at least one product to the delivery.")

    normalized_quantities: dict[int, int] = {}
    for product_id, quantity in quantities.items():
        if (
            isinstance(product_id, bool)
            or not isinstance(product_id, int)
            or product_id < 1
            or isinstance(quantity, bool)
            or not isinstance(quantity, int)
            or quantity < 1
            or quantity > MAX_STORED_INTEGER
        ):
            raise ReceivingValidationError("Delivery quantities must be positive whole numbers.")
        combined = normalized_quantities.get(product_id, 0) + quantity
        if combined > MAX_STORED_INTEGER:
            raise ReceivingValidationError("A delivery quantity exceeds the supported maximum.")
        normalized_quantities[product_id] = combined

    if not isinstance(reference_number, str) or not isinstance(notes, str):
        raise ReceivingValidationError("Delivery reference and notes must be text.")
    reference = re.sub(r"\s+", " ", reference_number).strip() or None
    note_text = re.sub(r"\s+", " ", notes).strip() or None
    if reference is not None and len(reference) > 100:
        raise ReceivingValidationError("Reference number cannot exceed 100 characters.")
    if note_text is not None and len(note_text) > 2000:
        raise ReceivingValidationError("Delivery notes cannot exceed 2000 characters.")

    supplier = await session.get(Supplier, supplier_id)
    if supplier is None or not supplier.is_active:
        raise SupplierNotFoundError("Choose an active supplier before receiving stock.")

    receipt = StockReceipt(
        supplier_id=supplier.id,
        receipt_number=_receipt_number(),
        supplier_name_snapshot=supplier.name,
        reference_number=reference,
        notes=note_text,
        received_by_user_id=actor_user_id,
        received_by_username_snapshot=actor_username.strip(),
    )
    session.add(receipt)
    # Insert the receipt header first so SQLite serializes writers before stock is read.
    await session.flush()

    receipt_items: list[StockReceiptItem] = []
    for product_id, quantity in sorted(normalized_quantities.items()):
        result = await session.execute(
            update(Product)
            .where(
                Product.id == product_id,
                Product.is_active.is_(True),
                Product.stock <= MAX_STORED_INTEGER - quantity,
            )
            .values(
                stock=Product.stock + quantity,
                updated_at=utc_now_naive(),
            )
        )
        if result.rowcount != 1:
            product = await session.get(Product, product_id)
            if product is None or not product.is_active:
                raise ReceivingProductUnavailableError(
                    "A product in this delivery is no longer available."
                )
            if product.stock > MAX_STORED_INTEGER - quantity:
                raise StockCapacityExceededError(
                    f"Receiving this quantity would exceed the stock limit for {product.name}."
                )
            raise ReceivingProductUnavailableError(
                "A product in this delivery could not be updated. Refresh and try again."
            )

        product = await session.get(Product, product_id, populate_existing=True)
        if product is None:
            raise ReceivingProductUnavailableError(
                "A product in this delivery is no longer available."
            )
        stock_after = product.stock
        stock_before = stock_after - quantity
        receipt_items.append(
            StockReceiptItem(
                receipt_id=receipt.id,
                product_id=product.id,
                sku_snapshot=product.sku,
                product_name_snapshot=product.name,
                quantity=quantity,
                stock_before=stock_before,
                stock_after=stock_after,
            )
        )
        await record_stock_movement(
            session,
            product=product,
            stock_before=stock_before,
            stock_after=stock_after,
            reason=(
                f"Supplier delivery from {supplier.name} "
                f"(receipt {receipt.receipt_number})"
            ),
            movement_type="adjustment",
            actor_user_id=actor_user_id,
            actor_username=actor_username,
        )

    session.add_all(receipt_items)
    await session.flush()
    return receipt


async def list_recent_receipts(
    session: AsyncSession,
    *,
    limit: int = 100,
) -> list[ReceiptRecord]:
    """Return recent receipts with item and stock snapshots for the Admin view."""
    receipt_result = await session.scalars(
        select(StockReceipt)
        .order_by(StockReceipt.received_at.desc(), StockReceipt.id.desc())
        .limit(limit)
    )
    receipts = list(receipt_result.all())
    if not receipts:
        return []

    receipt_ids = [receipt.id for receipt in receipts]
    item_result = await session.scalars(
        select(StockReceiptItem)
        .where(StockReceiptItem.receipt_id.in_(receipt_ids))
        .order_by(StockReceiptItem.receipt_id, StockReceiptItem.id)
    )
    grouped_items: dict[int, list[StockReceiptItem]] = {receipt_id: [] for receipt_id in receipt_ids}
    for item in item_result.all():
        grouped_items[item.receipt_id].append(item)

    return [
        ReceiptRecord(
            receipt_number=receipt.receipt_number,
            supplier_name=receipt.supplier_name_snapshot,
            reference_number=receipt.reference_number or "—",
            received_by=receipt.received_by_username_snapshot,
            received_at=receipt.received_at,
            notes=receipt.notes or "",
            items_summary="\n".join(
                f"{item.quantity} × {item.product_name_snapshot} "
                f"(SKU {item.sku_snapshot}; {item.stock_before} → {item.stock_after})"
                for item in grouped_items[receipt.id]
            ),
        )
        for receipt in receipts
    ]
