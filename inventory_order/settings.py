"""Small local settings with reversible environment overrides."""

from __future__ import annotations

import os


def _threshold(name: str, default: int) -> int:
    raw_value = os.getenv(name)
    if raw_value is None or raw_value.strip() == "":
        return default
    try:
        value = int(raw_value)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be an integer.") from exc
    if value < 0:
        raise RuntimeError(f"{name} cannot be negative.")
    return value


# Project defaults from docs/AGENTS.md: low stock at 1–5 units, overstock at 100+.
# Both can be overridden in local .env; thresholds are also saved per product.
DEFAULT_LOW_STOCK_THRESHOLD = _threshold("DEFAULT_LOW_STOCK_THRESHOLD", 5)
DEFAULT_OVER_STOCK_THRESHOLD = _threshold("DEFAULT_OVER_STOCK_THRESHOLD", 100)

if DEFAULT_OVER_STOCK_THRESHOLD <= DEFAULT_LOW_STOCK_THRESHOLD:
    raise RuntimeError(
        "DEFAULT_OVER_STOCK_THRESHOLD must exceed DEFAULT_LOW_STOCK_THRESHOLD."
    )
