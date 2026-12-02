"""Reflex application configuration for local development."""

from __future__ import annotations

import os
from pathlib import Path

import reflex as rx
from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parent
load_dotenv(PROJECT_ROOT / ".env", override=False)

# The Reflex dev watcher watches top-level files by default. SQLite's WAL and
# shared-memory sidecars change during normal reads/writes, so limit backend
# reload watching to the app source and its config file.
os.environ.setdefault(
    "REFLEX_HOT_RELOAD_OVERRIDE_PATHS",
    "inventory_order:rxconfig.py",
)

config = rx.Config(
    app_name="inventory_order",
    default_color_mode="dark",
    db_url=os.getenv("DATABASE_URL", "sqlite:///inventory.db"),
    async_db_url=os.getenv(
        "ASYNC_DATABASE_URL", "sqlite+aiosqlite:///inventory.db"
    ),
    plugins=[
        rx.plugins.RadixThemesPlugin(
            theme=rx.theme(
                appearance="inherit",
                accent_color="indigo",
                gray_color="slate",
                radius="medium",
            )
        )
    ],
    disable_plugins=[rx.plugins.SitemapPlugin],
)
