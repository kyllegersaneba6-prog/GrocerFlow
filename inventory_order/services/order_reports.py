"""CSV serialization for Admin order reports."""

from __future__ import annotations

import csv
import io
from collections.abc import Sequence
from datetime import datetime

from inventory_order.services.orders import AdminOrderEntry


def _spreadsheet_safe_text(value: str | None) -> str:
    """Neutralize spreadsheet formula prefixes in database-sourced text cells."""
    text = value or ""
    if text.lstrip().startswith(("=", "+", "-", "@", "\t", "\r", "\n")):
        return f"'{text}"
    return text


def _php_amount(centavos: int) -> str:
    return f"{centavos // 100}.{centavos % 100:02d}"


def _utc_timestamp(value: datetime) -> str:
    """Format the app's naive UTC database timestamps with an explicit suffix."""
    return value.strftime("%Y-%m-%d %H:%M:%S UTC")


def build_orders_csv(records: Sequence[AdminOrderEntry]) -> str:
    """Serialize one row per order item, using immutable order-line snapshots."""
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\r\n")
    writer.writerow(
        (
            "Order number",
            "Status",
            "Created at (UTC)",
            "Updated at (UTC)",
            "Customer username",
            "Customer email",
            "SKU",
            "Product",
            "Quantity",
            "Unit price (PHP)",
            "Line total (PHP)",
            "Order total (PHP)",
        )
    )

    for order in records:
        base = (
            _spreadsheet_safe_text(order.order_number),
            _spreadsheet_safe_text(order.status.title()),
            _utc_timestamp(order.created_at),
            _utc_timestamp(order.updated_at),
            _spreadsheet_safe_text(order.customer_username),
            _spreadsheet_safe_text(order.customer_email),
        )
        if not order.items:
            writer.writerow((*base, "", "", "", "", "", _php_amount(order.total_centavos)))
            continue
        for item in order.items:
            writer.writerow(
                (
                    *base,
                    _spreadsheet_safe_text(item.sku),
                    _spreadsheet_safe_text(item.name),
                    item.quantity,
                    _php_amount(item.unit_price_centavos),
                    _php_amount(item.line_total_centavos),
                    _php_amount(order.total_centavos),
                )
            )
    # UTF-8 BOM makes common spreadsheet apps detect names/emails correctly.
    return f"\ufeff{output.getvalue()}"
