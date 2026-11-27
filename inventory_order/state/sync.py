"""Minimal, authorized cross-client invalidation for Admin order and stock views."""

from __future__ import annotations

import reflex as rx
from sqlalchemy import select

from inventory_order.db import SessionFactory
from inventory_order.models import Order
from inventory_order.services.authentication import (
    AuthenticationRequired,
    AuthorizationDenied,
    require_role,
)


ADMIN_ORDER_STOCK_FEED = "admin-orders-stock"


class OrderInventorySyncState(rx.SharedState):
    """Share only a monotonic invalidation number; private rows stay per-client."""

    revision: int = 0

    async def _link_admin_client(self) -> bool:
        """Join the shared feed only after rechecking the persisted Admin role."""
        client_token = self.router.session.client_token
        try:
            async with SessionFactory.begin() as session:
                await require_role(
                    session,
                    client_token=client_token,
                    role="admin",
                )
        except (AuthenticationRequired, AuthorizationDenied):
            return False

        await self._link_to(ADMIN_ORDER_STOCK_FEED)
        return True

    async def _link_user_client(self) -> bool:
        """Join the invalidation feed after validating the persisted User session."""
        client_token = self.router.session.client_token
        try:
            async with SessionFactory.begin() as session:
                await require_role(
                    session,
                    client_token=client_token,
                    role="user",
                )
        except (AuthenticationRequired, AuthorizationDenied):
            return False

        await self._link_to(ADMIN_ORDER_STOCK_FEED)
        return True

    async def _publish_user_order_change(self, *, order_id: int) -> bool:
        """Signal a committed order or stock change for an owned User order."""
        client_token = self.router.session.client_token
        try:
            async with SessionFactory.begin() as session:
                principal = await require_role(
                    session,
                    client_token=client_token,
                    role="user",
                )
                owns_order = await session.scalar(
                    select(Order.id).where(
                        Order.id == order_id,
                        Order.user_id == principal.user_id,
                    )
                )
        except (AuthenticationRequired, AuthorizationDenied):
            return False

        if owns_order is None:
            return False

        linked_state = await self._link_to(ADMIN_ORDER_STOCK_FEED)
        linked_state.revision += 1
        return True

    async def _publish_user_checkout(self, *, order_id: int) -> bool:
        """Backward-compatible checkout event; private data is still rechecked."""
        return await self._publish_user_order_change(order_id=order_id)

    async def _publish_admin_change(self) -> bool:
        """Publish an Admin order-status commit after its DB transaction closes."""
        client_token = self.router.session.client_token
        try:
            async with SessionFactory.begin() as session:
                await require_role(
                    session,
                    client_token=client_token,
                    role="admin",
                )
        except (AuthenticationRequired, AuthorizationDenied):
            return False

        linked_state = await self._link_to(ADMIN_ORDER_STOCK_FEED)
        linked_state.revision += 1
        return True
