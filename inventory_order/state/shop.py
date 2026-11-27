"""User catalog and session-isolated cart state."""

from __future__ import annotations

from dataclasses import dataclass

import reflex as rx
from reflex.event import EventSpec
from sqlalchemy.exc import SQLAlchemyError

from inventory_order.db import SessionFactory
from inventory_order.models import Product
from inventory_order.services.cart import (
    CartError,
    CartLine,
    CartSnapshot,
    build_cart_snapshot,
    ensure_within_stock,
    get_available_product,
    list_available_products,
    parse_quantity,
)
from inventory_order.services.catalog import format_price
from inventory_order.services.authentication import Principal
from inventory_order.services.checkout import (
    CheckoutError,
    CheckoutPriceChangedError,
    EmptyCartError,
    InsufficientStockError,
    ProductUnavailableError,
    create_order_from_cart,
    new_checkout_key,
)
from inventory_order.state.auth import AuthState
from inventory_order.state.sync import OrderInventorySyncState


@dataclass(frozen=True, slots=True)
class CatalogProduct:
    product_id: int
    sku: str
    name: str
    description: str
    category: str
    price_display: str
    stock: int


@dataclass(frozen=True, slots=True)
class CartItemView:
    product_id: int
    sku: str
    name: str
    price_display: str
    quantity: int
    available_stock: int
    line_total_display: str


def _catalog_row(product: Product) -> CatalogProduct:
    if product.id is None:
        raise RuntimeError("Product must be persisted before it is shown in the catalog.")
    return CatalogProduct(
        product_id=product.id,
        sku=product.sku,
        name=product.name,
        description=product.description or "",
        category=product.category or "",
        price_display=format_price(product.price_centavos),
        stock=product.stock,
    )


def _cart_row(line: CartLine) -> CartItemView:
    return CartItemView(
        product_id=line.product_id,
        sku=line.sku,
        name=line.name,
        price_display=format_price(line.price_centavos),
        quantity=line.quantity,
        available_stock=line.available_stock,
        line_total_display=format_price(line.line_total_centavos),
    )


class ShopState(AuthState):
    """Public display state backed by private per-Reflex-client cart quantities."""

    catalog_products: list[CatalogProduct] = []
    cart_items: list[CartItemView] = []
    cart_subtotal_centavos: int = 0
    cart_subtotal_display: str = "₱0.00"
    cart_total_display: str = "₱0.00"
    catalog_search: str = ""
    cart_busy: bool = False
    is_loading: bool = False
    pending_add_product_id: int | None = None
    notice: str = ""
    notice_kind: str = "info"
    quantity_editor_open: bool = False
    selected_quantity_product_id: int | None = None
    selected_quantity_product_name: str = ""
    quantity_draft: str = "1"
    quantity_error: str = ""
    checkout_confirmation_open: bool = False
    checkout_review_pending: bool = False
    checkout_busy: bool = False
    checkout_price_warning: str = ""
    checkout_inventory_warning: str = ""
    checkout_total_display: str = "₱0.00"
    last_order_number: str = ""
    last_order_total_display: str = ""
    cart_owner_username: str = ""

    # Reflex underscore vars stay on the server and are scoped to this client's
    # state instance. Only product IDs and quantities live here; prices are always
    # queried from SQLite before the UI cart snapshot is rebuilt.
    _cart_quantities: dict[int, int] = {}
    _cart_price_centavos: dict[int, int] = {}
    _cart_owner_user_id: int | None = None
    _pending_checkout_quantities: dict[int, int] = {}
    _pending_checkout_prices: dict[int, int] = {}
    _checkout_key: str = ""
    _checkout_outcome_unknown: bool = False

    @rx.var
    def cart_quantity_count(self) -> int:
        """Return the total quantity for the cart icon badge."""
        return sum(item.quantity for item in self.cart_items)

    @rx.var
    def filtered_catalog(self) -> list[CatalogProduct]:
        query = self.catalog_search.strip().casefold()
        if not query:
            return self.catalog_products
        return [
            product
            for product in self.catalog_products
            if query
            in " ".join(
                (product.sku, product.name, product.category, product.description)
            ).casefold()
        ]

    async def _authorize_user(self) -> tuple[bool, str | None]:
        """Check the persisted User role and clear this view on any denial."""
        principal, redirect_to = await self._get_user_principal()
        return principal is not None, redirect_to

    async def _get_user_principal(self) -> tuple[Principal | None, str | None]:
        """Resolve the persisted user principal and discard private data on denial."""
        try:
            principal, redirect_to = await self._require_current_role("user")
        except SQLAlchemyError:
            self.auth_status = "anonymous"
            self.username = ""
            self.notice = "Access could not be verified. Please sign in again."
            self.notice_kind = "error"
            principal, redirect_to = None, "/login"
        if principal is not None:
            if (
                self._cart_owner_user_id is not None
                and self._cart_owner_user_id != principal.user_id
            ):
                # A browser tab can be reauthenticated as another account. Never
                # carry the previous account's private cart into the new identity.
                self._clear_cart_view()
                self._reset_checkout_attempt()
                self._clear_order_receipt()
                self.notice = ""
            self._cart_owner_user_id = principal.user_id
            self.cart_owner_username = principal.username
            return principal, None
        self._clear_cart_view()
        self._reset_checkout_attempt()
        self._clear_order_receipt()
        self._cart_owner_user_id = None
        self.cart_owner_username = ""
        self.catalog_products = []
        self.quantity_editor_open = False
        self.selected_quantity_product_id = None
        return None, redirect_to or "/login"

    def _clear_cart_view(self) -> None:
        self._cart_quantities = {}
        self._cart_price_centavos = {}
        self.cart_items = []
        self.cart_subtotal_centavos = 0
        self.cart_subtotal_display = format_price(0)
        self.cart_total_display = format_price(0)

    def _clear_order_receipt(self) -> None:
        """Remove account-private confirmation data from this browser state."""
        self.last_order_number = ""
        self.last_order_total_display = ""

    def _block_cart_change_during_checkout_retry(self) -> EventSpec | None:
        """Keep the idempotency key/cart stable after an ambiguous DB response."""
        if not self._checkout_outcome_unknown:
            return None
        self.notice = (
            "The order result is still being checked. Retry checkout confirmation "
            "before changing or clearing your cart."
        )
        self.notice_kind = "warning"
        return rx.toast.warning(self.notice)

    def _reset_checkout_attempt(self) -> None:
        """Invalidate a quote when its cart changes; a retry keeps its key."""
        self.checkout_confirmation_open = False
        self.checkout_price_warning = ""
        self.checkout_inventory_warning = ""
        self.checkout_total_display = format_price(0)
        self._pending_checkout_quantities = {}
        self._pending_checkout_prices = {}
        self._checkout_key = ""
        self._checkout_outcome_unknown = False

    def _apply_snapshot(self, snapshot: CartSnapshot) -> None:
        self._cart_quantities = snapshot.normalized_quantities
        self.cart_items = [_cart_row(line) for line in snapshot.lines]
        self.cart_subtotal_centavos = snapshot.subtotal_centavos
        self.cart_subtotal_display = format_price(snapshot.subtotal_centavos)
        self.cart_total_display = format_price(snapshot.subtotal_centavos)
        if snapshot.adjustments:
            self.notice = " ".join(adjustment.message for adjustment in snapshot.adjustments)
            self.notice_kind = "info"

    async def _refresh_catalog_and_cart(
        self,
        quantities: dict[int, int] | None = None,
        price_snapshots: dict[int, int] | None = None,
    ) -> CartSnapshot:
        """Reload the catalog and atomically apply a DB-refreshed cart snapshot."""
        candidate_quantities = self._cart_quantities if quantities is None else quantities
        async with SessionFactory() as session:
            products = await list_available_products(session)
            snapshot = await build_cart_snapshot(session, candidate_quantities)
        self.catalog_products = [_catalog_row(product) for product in products]
        self._apply_snapshot(snapshot)
        candidates = self._cart_price_centavos if price_snapshots is None else price_snapshots
        self._cart_price_centavos = {
            line.product_id: candidates.get(line.product_id, line.price_centavos)
            for line in snapshot.lines
        }
        return snapshot

    async def load_shop(self) -> EventSpec | None:
        """Page-load handler; protect the view before querying product data."""
        self.is_loading = True
        try:
            authorized, redirect_to = await self._authorize_user()
            if not authorized:
                return rx.redirect(redirect_to or "/login")
            await self._link_user_notification_feed()
            self.notice = ""
            self.notice_kind = "info"
            await self._refresh_catalog_and_cart()
            if self.notice:
                return rx.toast.info(self.notice, duration=5000)
        except SQLAlchemyError:
            self.notice = "Catalog could not be loaded. Please try again."
            self.notice_kind = "error"
            return rx.toast.error(self.notice)
        finally:
            self.is_loading = False
            self.pending_navigation = ""
        return None

    async def refresh_shop(self) -> EventSpec | None:
        return await self.load_shop()

    def begin_shop_refresh(self) -> None:
        """Show the refresh spinner before the catalog query starts."""
        if not self.cart_busy and not self.checkout_busy:
            self.is_loading = True

    def begin_add_to_cart(self, product_id: int) -> None:
        """Mark the product whose Add to cart button was clicked."""
        if not (self.cart_busy or self.checkout_busy or self.is_loading):
            self.pending_add_product_id = product_id

    async def add_to_cart(self, product_id: int) -> EventSpec | None:
        """Add one unit after checking current product status and stock in SQLite."""
        self.cart_busy = True
        try:
            authorized, redirect_to = await self._authorize_user()
            if not authorized:
                return rx.redirect(redirect_to or "/login")
            retry_block = self._block_cart_change_during_checkout_retry()
            if retry_block is not None:
                return retry_block
            async with SessionFactory() as session:
                product = await get_available_product(session, product_id=product_id)
                current_quantity = self._cart_quantities.get(product_id, 0)
                ensure_within_stock(
                    current_quantity + 1,
                    available_stock=product.stock,
                )
                candidate = dict(self._cart_quantities)
                candidate[product_id] = current_quantity + 1
                candidate_prices = dict(self._cart_price_centavos)
                candidate_prices.setdefault(product_id, product.price_centavos)
                await self._refresh_catalog_and_cart(candidate, candidate_prices)
            if product_id not in self._cart_quantities:
                self.notice = f"{product.name} became unavailable and was not added."
                self.notice_kind = "error"
                return rx.toast.error(self.notice)
        except (CartError, TypeError) as exc:
            self.notice = str(exc) or "That product could not be added."
            self.notice_kind = "error"
            return rx.toast.error(self.notice)
        except SQLAlchemyError:
            self.notice = "Cart could not be updated. Please try again."
            self.notice_kind = "error"
            return rx.toast.error(self.notice)
        finally:
            self.cart_busy = False
            self.pending_add_product_id = None

        self._reset_checkout_attempt()
        self.notice = "Item added to your cart."
        self.notice_kind = "success"
        return rx.toast.success(self.notice)

    async def increase_quantity(self, product_id: int) -> EventSpec | None:
        authorized, redirect_to = await self._authorize_user()
        if not authorized:
            return rx.redirect(redirect_to or "/login")
        retry_block = self._block_cart_change_during_checkout_retry()
        if retry_block is not None:
            return retry_block
        if product_id not in self._cart_quantities:
            self.notice = "That item is not in your cart."
            self.notice_kind = "error"
            return rx.toast.error(self.notice)
        self.cart_busy = True
        try:
            async with SessionFactory() as session:
                product = await get_available_product(session, product_id=product_id)
                current_quantity = min(self._cart_quantities[product_id], product.stock)
                ensure_within_stock(current_quantity + 1, available_stock=product.stock)
                candidate = dict(self._cart_quantities)
                candidate[product_id] = current_quantity + 1
                await self._refresh_catalog_and_cart(candidate)
        except (CartError, TypeError) as exc:
            self.notice = str(exc) or "Quantity could not be increased."
            self.notice_kind = "error"
            return rx.toast.error(self.notice)
        except SQLAlchemyError:
            self.notice = "Cart could not be updated. Please try again."
            self.notice_kind = "error"
            return rx.toast.error(self.notice)
        finally:
            self.cart_busy = False
        self._reset_checkout_attempt()
        self.notice = "Quantity increased."
        self.notice_kind = "success"
        return rx.toast.success(self.notice)

    async def decrease_quantity(self, product_id: int) -> EventSpec | None:
        authorized, redirect_to = await self._authorize_user()
        if not authorized:
            return rx.redirect(redirect_to or "/login")
        retry_block = self._block_cart_change_during_checkout_retry()
        if retry_block is not None:
            return retry_block
        current_quantity = self._cart_quantities.get(product_id)
        if current_quantity is None:
            self.notice = "That item is not in your cart."
            self.notice_kind = "error"
            return rx.toast.error(self.notice)
        if current_quantity <= 1:
            self.notice = "Quantity cannot go below 1. Use Remove to delete the item."
            self.notice_kind = "error"
            return rx.toast.error(self.notice)
        self.cart_busy = True
        try:
            async with SessionFactory() as session:
                product = await get_available_product(session, product_id=product_id)
                candidate = dict(self._cart_quantities)
                candidate[product_id] = min(current_quantity - 1, product.stock)
                await self._refresh_catalog_and_cart(candidate)
        except (CartError, TypeError) as exc:
            self.notice = str(exc) or "Quantity could not be decreased."
            self.notice_kind = "error"
            return rx.toast.error(self.notice)
        except SQLAlchemyError:
            self.notice = "Cart could not be updated. Please try again."
            self.notice_kind = "error"
            return rx.toast.error(self.notice)
        finally:
            self.cart_busy = False
        self._reset_checkout_attempt()
        self.notice = "Quantity decreased."
        self.notice_kind = "success"
        return rx.toast.success(self.notice)

    async def remove_from_cart(self, product_id: int) -> EventSpec | None:
        authorized, redirect_to = await self._authorize_user()
        if not authorized:
            return rx.redirect(redirect_to or "/login")
        retry_block = self._block_cart_change_during_checkout_retry()
        if retry_block is not None:
            return retry_block
        if product_id not in self._cart_quantities:
            self.notice = "That item is not in your cart."
            self.notice_kind = "error"
            return rx.toast.error(self.notice)
        candidate = dict(self._cart_quantities)
        candidate.pop(product_id, None)
        candidate_prices = dict(self._cart_price_centavos)
        candidate_prices.pop(product_id, None)
        self.quantity_editor_open = False
        self.selected_quantity_product_id = None
        try:
            await self._refresh_catalog_and_cart(candidate, candidate_prices)
        except SQLAlchemyError:
            self.notice = "Cart was changed, but current prices could not refresh. Reload the page."
            self.notice_kind = "error"
            return rx.toast.error(self.notice)
        self._reset_checkout_attempt()
        self.notice = "Item removed from your cart."
        self.notice_kind = "success"
        return rx.toast.success(self.notice)

    async def clear_cart(self) -> EventSpec | None:
        authorized, redirect_to = await self._authorize_user()
        if not authorized:
            return rx.redirect(redirect_to or "/login")
        retry_block = self._block_cart_change_during_checkout_retry()
        if retry_block is not None:
            return retry_block
        if not self._cart_quantities:
            self.notice = "Your cart is already empty."
            self.notice_kind = "info"
            return rx.toast.info(self.notice)
        self._clear_cart_view()
        self._reset_checkout_attempt()
        self.quantity_editor_open = False
        self.selected_quantity_product_id = None
        self.notice = "Cart cleared."
        self.notice_kind = "success"
        return rx.toast.success(self.notice)

    async def begin_quantity_edit(self, product_id: int) -> EventSpec | None:
        authorized, redirect_to = await self._authorize_user()
        if not authorized:
            return rx.redirect(redirect_to or "/login")
        retry_block = self._block_cart_change_during_checkout_retry()
        if retry_block is not None:
            return retry_block
        if product_id not in self._cart_quantities:
            self.notice = "That item is not in your cart."
            self.notice_kind = "error"
            return rx.toast.error(self.notice)
        try:
            async with SessionFactory() as session:
                product = await get_available_product(session, product_id=product_id)
            quantity = min(self._cart_quantities[product_id], product.stock)
            candidate = dict(self._cart_quantities)
            candidate[product_id] = quantity
            await self._refresh_catalog_and_cart(candidate)
            self.selected_quantity_product_id = product_id
            self.selected_quantity_product_name = product.name
            self.quantity_draft = str(quantity)
            self.quantity_error = ""
            self.quantity_editor_open = True
        except (CartError, TypeError) as exc:
            self.notice = str(exc)
            self.notice_kind = "error"
            return rx.toast.error(self.notice)
        except SQLAlchemyError:
            self.notice = "Current product availability could not be checked."
            self.notice_kind = "error"
            return rx.toast.error(self.notice)
        return None

    async def set_quantity_draft(self, value: str) -> None:
        authorized, _ = await self._authorize_user()
        if authorized:
            self.quantity_draft = value

    async def save_quantity_edit(self) -> EventSpec | None:
        authorized, redirect_to = await self._authorize_user()
        if not authorized:
            return rx.redirect(redirect_to or "/login")
        retry_block = self._block_cart_change_during_checkout_retry()
        if retry_block is not None:
            return retry_block
        product_id = self.selected_quantity_product_id
        if product_id is None or product_id not in self._cart_quantities:
            self.quantity_error = "Choose a cart item before editing its quantity."
            return rx.toast.error(self.quantity_error)
        self.cart_busy = True
        try:
            quantity = parse_quantity(self.quantity_draft)
            async with SessionFactory() as session:
                product = await get_available_product(session, product_id=product_id)
                ensure_within_stock(quantity, available_stock=product.stock)
                product_name = product.name
                candidate = dict(self._cart_quantities)
                candidate[product_id] = quantity
                await self._refresh_catalog_and_cart(candidate)
        except (CartError, TypeError) as exc:
            self.quantity_error = str(exc) or "Quantity could not be saved."
            self.notice = self.quantity_error
            self.notice_kind = "error"
            return rx.toast.error(self.quantity_error)
        except SQLAlchemyError:
            self.quantity_error = "Cart could not be updated. Please try again."
            self.notice = self.quantity_error
            self.notice_kind = "error"
            return rx.toast.error(self.quantity_error)
        finally:
            self.cart_busy = False
        self.quantity_editor_open = False
        self.selected_quantity_product_id = None
        self.quantity_error = ""
        self._reset_checkout_attempt()
        self.notice = f"Quantity updated for {product_name}."
        self.notice_kind = "success"
        return rx.toast.success(self.notice)

    async def cancel_quantity_edit(self) -> None:
        authorized, _ = await self._authorize_user()
        if not authorized:
            return
        self.quantity_editor_open = False
        self.selected_quantity_product_id = None
        self.quantity_error = ""

    async def set_catalog_search(self, value: str) -> None:
        authorized, _ = await self._authorize_user()
        if authorized:
            self.catalog_search = value

    def begin_checkout_review(self) -> None:
        """Publish checkout-review loading state before querying the cart."""
        if not self.cart_busy and not self.checkout_busy:
            self.checkout_review_pending = True

    async def start_checkout(self) -> EventSpec | None:
        """Keep the Review checkout spinner active for the quote lookup."""
        self.checkout_review_pending = True
        try:
            return await self._start_checkout()
        finally:
            self.checkout_review_pending = False

    async def _start_checkout(self) -> EventSpec | None:
        """Reload the quote and open the explicit order confirmation panel."""
        authorized, redirect_to = await self._authorize_user()
        if not authorized:
            return rx.redirect(redirect_to or "/login")
        retry_block = self._block_cart_change_during_checkout_retry()
        if retry_block is not None:
            return retry_block
        if self.checkout_busy or self.cart_busy:
            return None
        self.checkout_busy = True
        try:
            snapshot = await self._refresh_catalog_and_cart()
        except SQLAlchemyError:
            self.notice = "Current prices and stock could not be checked. Please try again."
            self.notice_kind = "error"
            return rx.toast.error(self.notice)
        finally:
            self.checkout_busy = False

        if not snapshot.lines:
            self._reset_checkout_attempt()
            self.notice = "Your cart is empty or its products are no longer available."
            self.notice_kind = "error"
            return rx.toast.error(self.notice)

        prior_prices = dict(self._cart_price_centavos)
        current_prices = {
            line.product_id: line.price_centavos for line in snapshot.lines
        }
        changed_lines = [
            line
            for line in snapshot.lines
            if line.product_id in prior_prices
            and prior_prices[line.product_id] != line.price_centavos
        ]
        self._reset_checkout_attempt()
        self._pending_checkout_quantities = dict(snapshot.normalized_quantities)
        self._pending_checkout_prices = current_prices
        self._checkout_key = new_checkout_key()
        self.checkout_total_display = format_price(snapshot.subtotal_centavos)
        self.checkout_price_warning = " ".join(
            f"{line.name} changed from {format_price(prior_prices[line.product_id])} "
            f"to {format_price(line.price_centavos)}."
            for line in changed_lines
        )
        self.checkout_inventory_warning = " ".join(
            adjustment.message for adjustment in snapshot.adjustments
        )
        self.checkout_confirmation_open = True
        self.notice = (
            "Stock changed; review the adjusted cart and total before confirming."
            if snapshot.adjustments
            else "Review the current stock and total, then confirm your order."
        )
        self.notice_kind = "info"
        return None

    async def cancel_checkout(self) -> EventSpec | None:
        authorized, _ = await self._authorize_user()
        if authorized:
            retry_block = self._block_cart_change_during_checkout_retry()
            if retry_block is not None:
                return retry_block
            self._reset_checkout_attempt()
        return None

    async def confirm_checkout(self) -> EventSpec | None:
        """Place an order from a server-held quote; retries use one stable key."""
        principal, redirect_to = await self._get_user_principal()
        if principal is None:
            return rx.redirect(redirect_to or "/login")
        if self.checkout_busy:
            return None
        if not self._checkout_key or not self._pending_checkout_quantities:
            self.notice = "Review your cart before confirming checkout."
            self.notice_kind = "error"
            return rx.toast.error(self.notice)

        self.checkout_busy = True
        try:
            result = await create_order_from_cart(
                SessionFactory,
                user_id=principal.user_id,
                quantities=dict(self._pending_checkout_quantities),
                expected_prices=dict(self._pending_checkout_prices),
                checkout_key=self._checkout_key,
            )
        except CheckoutPriceChangedError as exc:
            old_prices = dict(self._pending_checkout_prices)
            try:
                snapshot = await self._refresh_catalog_and_cart()
                self._pending_checkout_quantities = dict(snapshot.normalized_quantities)
                self._pending_checkout_prices = {
                    line.product_id: line.price_centavos for line in snapshot.lines
                }
                self.checkout_total_display = format_price(snapshot.subtotal_centavos)
                self.checkout_price_warning = " ".join(
                    f"{line.name} changed from {format_price(old_prices.get(line.product_id, line.price_centavos))} "
                    f"to {format_price(line.price_centavos)}. Review and confirm again."
                    for line in snapshot.lines
                    if old_prices.get(line.product_id, line.price_centavos)
                    != line.price_centavos
                ) or str(exc)
                self.checkout_inventory_warning = " ".join(
                    adjustment.message for adjustment in snapshot.adjustments
                )
            except SQLAlchemyError:
                self.checkout_price_warning = str(exc)
            self.checkout_confirmation_open = True
            self.notice = "A price changed after review. Confirm again to accept the current total."
            self.notice_kind = "info"
            return rx.toast.info(self.notice)
        except (InsufficientStockError, ProductUnavailableError, EmptyCartError, CheckoutError) as exc:
            self._reset_checkout_attempt()
            try:
                await self._refresh_catalog_and_cart()
            except SQLAlchemyError:
                pass
            self.checkout_confirmation_open = False
            self.notice = str(exc)
            self.notice_kind = "error"
            return rx.toast.error(self.notice)
        except SQLAlchemyError:
            # Retain the key and quoted cart because the outcome of a connection
            # failure can be uncertain; retrying will resolve through idempotency.
            self._checkout_outcome_unknown = True
            self.notice = (
                "The order could not be confirmed. Retry checkout confirmation safely "
                "before changing your cart."
            )
            self.notice_kind = "warning"
            return rx.toast.warning(self.notice)
        finally:
            self.checkout_busy = False

        # Publish for both first-try commits and idempotent retries. The retry
        # path recovers a SharedState signal if the first response was lost.
        # The signal contains only a revision; Admin clients requery SQLite.
        sync_published = True
        try:
            sync_state = await self.get_state(OrderInventorySyncState)
            sync_published = await sync_state._publish_user_checkout(
                order_id=result.order_id
            )
        except Exception:
            # The order is already committed. Keep its success visible and
            # never imply that a live signal failure rolled checkout back.
            sync_published = False
        self._checkout_outcome_unknown = False
        self._clear_cart_view()
        self.quantity_editor_open = False
        self.selected_quantity_product_id = None
        self.quantity_error = ""
        self.checkout_confirmation_open = False
        self.checkout_price_warning = ""
        self.checkout_inventory_warning = ""
        self.last_order_number = result.order_number
        self.last_order_total_display = format_price(result.total_centavos)
        self.notice = f"Order {result.order_number} was placed. No payment was processed."
        self.notice_kind = "success"
        catalog_refreshed = True
        try:
            # The order is committed and the cart is cleared; update availability
            # in this same browser so the shopper does not see pre-checkout stock.
            await self._refresh_catalog_and_cart(quantities={})
        except SQLAlchemyError:
            catalog_refreshed = False
            self.notice += (
                " The catalog stock display could not be refreshed; use Refresh "
                "to check current availability."
            )
        if not sync_published:
            self.notice += " Admin live refresh could not be signaled; the order remains saved."
        if not sync_published or not catalog_refreshed:
            return rx.toast.warning(self.notice)
        return rx.toast.success(self.notice)

    async def logout(self) -> EventSpec:
        self._clear_cart_view()
        self._reset_checkout_attempt()
        self._clear_order_receipt()
        self._cart_owner_user_id = None
        self.cart_owner_username = ""
        self.catalog_products = []
        self.quantity_editor_open = False
        self.selected_quantity_product_id = None
        self.quantity_draft = "1"
        return await self._logout()
