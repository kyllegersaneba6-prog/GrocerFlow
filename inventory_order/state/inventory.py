"""Admin inventory state; all database and mutation events recheck persisted role."""

from __future__ import annotations

from dataclasses import dataclass

import reflex as rx
from reflex.event import EventSpec
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from inventory_order.db import SessionFactory
from inventory_order.models import Product
from inventory_order.services.catalog import (
    DuplicateSKUError,
    ProductNotFoundError,
    ProductRemoval,
    ProductValidationError,
    PRODUCT_CATEGORY_OPTIONS,
    StockStatus,
    create_product,
    format_price,
    get_product,
    list_products,
    parse_nonnegative_integer,
    parse_price_to_centavos,
    restock_recommendation,
    remove_product,
    set_product_stock,
    stock_status,
    update_product,
)
from inventory_order.services.authentication import (
    AuthenticationRequired,
    AuthorizationDenied,
    require_role,
)
from inventory_order.services.stock_history import (
    STOCK_CHANGE_REASON_OPTIONS,
    StockMovementValidationError,
    record_stock_movement,
)
from inventory_order.services.notifications import notify_admins_low_stock_transition
from inventory_order.settings import (
    DEFAULT_LOW_STOCK_THRESHOLD,
    DEFAULT_OVER_STOCK_THRESHOLD,
)
from inventory_order.state.auth import AuthState
from inventory_order.state.sync import OrderInventorySyncState


@dataclass(frozen=True, slots=True)
class InventoryRow:
    """Client-safe product projection with display-ready calculated status."""

    id: int
    sku: str
    name: str
    description: str
    category: str
    price_display: str
    stock: int
    low_stock_threshold: int
    over_stock_threshold: int
    restock_target_quantity: int
    suggested_restock_quantity: int
    stock_status: str
    status_label: str
    is_active: bool


def _filter_inventory_rows(
    rows: list[InventoryRow],
    *,
    query: str,
    category_filter: str,
    status_filter: str,
    activity_filter: str,
) -> list[InventoryRow]:
    normalized_query = query.strip().casefold()
    normalized_category = category_filter.strip().casefold()
    filtered: list[InventoryRow] = []
    for product in rows:
        if activity_filter == "active" and not product.is_active:
            continue
        if activity_filter == "archived" and product.is_active:
            continue
        if normalized_category and product.category.strip().casefold() != normalized_category:
            continue
        if status_filter != "all" and product.stock_status != status_filter:
            continue
        searchable = " ".join(
            (product.sku, product.name, product.category, product.description)
        ).casefold()
        if normalized_query and normalized_query not in searchable:
            continue
        filtered.append(product)
    return filtered


_STATUS_PRESENTATION: dict[StockStatus, tuple[str, str]] = {
    StockStatus.OUT_OF_STOCK: ("Out of stock", "red"),
    StockStatus.LOW_STOCK: ("Low stock", "orange"),
    StockStatus.NORMAL: ("Normal", "green"),
    StockStatus.OVER_STOCK: ("Overstock", "blue"),
}


def _to_row(product: Product) -> InventoryRow:
    if product.id is None:
        raise RuntimeError("Product must be saved before it is shown in inventory.")
    status = stock_status(
        product.stock,
        product.low_stock_threshold,
        product.over_stock_threshold,
    )
    restock_target, suggested_quantity = restock_recommendation(
        product.stock,
        product.low_stock_threshold,
        product.over_stock_threshold,
    )
    label, _color = _STATUS_PRESENTATION[status]
    return InventoryRow(
        id=product.id,
        sku=product.sku,
        name=product.name,
        description=product.description or "",
        category=product.category or "",
        price_display=format_price(product.price_centavos),
        stock=product.stock,
        low_stock_threshold=product.low_stock_threshold,
        over_stock_threshold=product.over_stock_threshold,
        restock_target_quantity=restock_target,
        suggested_restock_quantity=suggested_quantity,
        stock_status=status.value,
        status_label=label,
        is_active=product.is_active,
    )


class InventoryState(AuthState):
    """Role-protected inventory table, filters, form, stock and remove workflows."""

    products: list[InventoryRow] = []
    local_inventory_revision: int = 0
    search_query: str = ""
    category_filter: str = ""
    status_filter: str = "all"
    activity_filter: str = "active"
    is_loading: bool = False
    is_saving: bool = False
    notice: str = ""
    notice_kind: str = "info"

    product_form_open: bool = False
    editing_product_id: int | None = None
    form_sku: str = ""
    form_name: str = ""
    form_description: str = ""
    form_category: str = ""
    form_price_php: str = ""
    form_stock: str = "0"
    form_stock_reason: str = "Initial stock"
    form_low_stock_threshold: str = str(DEFAULT_LOW_STOCK_THRESHOLD)
    form_over_stock_threshold: str = str(DEFAULT_OVER_STOCK_THRESHOLD)
    form_is_active: bool = True
    form_error: str = ""

    stock_editor_open: bool = False
    stock_product_id: int | None = None
    stock_product_name: str = ""
    stock_new_value: str = "0"
    stock_reason: str = ""
    stock_error: str = ""

    @rx.var
    def category_options(self) -> list[str]:
        """Offer standard grocery categories and preserve existing custom ones."""
        options = list(PRODUCT_CATEGORY_OPTIONS)
        for product in self.products:
            category = product.category.strip()
            if category and category not in options:
                options.append(category)
        if self.form_category and self.form_category not in options:
            options.append(self.form_category)
        return options

    @rx.var
    def filtered_products(self) -> list[InventoryRow]:
        """Filter the latest local snapshot synchronously for state consumers."""
        return _filter_inventory_rows(
            self.products,
            query=self.search_query,
            category_filter=self.category_filter,
            status_filter=self.status_filter,
            activity_filter=self.activity_filter,
        )

    @rx.var
    async def live_filtered_products(self) -> list[InventoryRow]:
        """Requery persisted inventory on shared or local invalidation."""
        try:
            shared_state = await self.get_state(OrderInventorySyncState)
            _revision = shared_state.revision
            _local_revision = self.local_inventory_revision
            async with SessionFactory.begin() as session:
                await require_role(
                    session,
                    client_token=self.router.session.client_token,
                    role="admin",
                )
                products = await list_products(session, include_inactive=True)
        except (AuthenticationRequired, AuthorizationDenied):
            return []
        except SQLAlchemyError:
            return []
        rows = [_to_row(product) for product in products]
        return _filter_inventory_rows(
            rows,
            query=self.search_query,
            category_filter=self.category_filter,
            status_filter=self.status_filter,
            activity_filter=self.activity_filter,
        )

    @rx.var
    async def live_restock_alerts(self) -> list[InventoryRow]:
        """Return active low/out-of-stock products with fresh restock suggestions."""
        try:
            shared_state = await self.get_state(OrderInventorySyncState)
            _revision = shared_state.revision
            _local_revision = self.local_inventory_revision
            async with SessionFactory.begin() as session:
                await require_role(
                    session,
                    client_token=self.router.session.client_token,
                    role="admin",
                )
                products = await list_products(session)
        except (AuthenticationRequired, AuthorizationDenied):
            return []
        except SQLAlchemyError:
            return []

        return [
            _to_row(product)
            for product in products
            if product.stock <= product.low_stock_threshold
        ]

    async def _authorize_inventory(self) -> tuple[bool, str | None]:
        """Authorize an Admin event and erase any old product projection on denial."""
        try:
            principal, redirect_to = await self._require_current_role("admin")
        except SQLAlchemyError:
            # Fail closed if the role store is unavailable; never retain old rows.
            self.auth_status = "anonymous"
            self.username = ""
            self.notice = "Access could not be verified. Please sign in again."
            self.notice_kind = "error"
            principal, redirect_to = None, "/login"
        if principal is not None:
            return True, None
        self.products = []
        self.product_form_open = False
        self.stock_editor_open = False
        self.editing_product_id = None
        self.stock_product_id = None
        return False, redirect_to or "/login"

    async def _refresh_products(self) -> None:
        """Reload authoritative product data after a committed operation."""
        async with SessionFactory() as session:
            products = await list_products(session, include_inactive=True)
            self.products = [_to_row(product) for product in products]
            self.local_inventory_revision += 1

    def _reset_product_form(self) -> None:
        self.editing_product_id = None
        self.form_sku = ""
        self.form_name = ""
        self.form_description = ""
        self.form_category = ""
        self.form_price_php = ""
        self.form_stock = "0"
        self.form_stock_reason = "Initial stock"
        self.form_low_stock_threshold = str(DEFAULT_LOW_STOCK_THRESHOLD)
        self.form_over_stock_threshold = str(DEFAULT_OVER_STOCK_THRESHOLD)
        self.form_is_active = True
        self.form_error = ""

    async def load_inventory(self) -> EventSpec | None:
        """Page-load and refresh handler, guarded before querying product data."""
        authorized, redirect_to = await self._authorize_inventory()
        if not authorized:
            return rx.redirect(redirect_to or "/login")
        try:
            shared_state = await self.get_state(OrderInventorySyncState)
            if not await shared_state._link_admin_client():
                return rx.redirect("/login")
        except Exception:
            self.notice = "Live inventory updates could not be connected. Please reload."
            self.notice_kind = "error"
            return rx.toast.error(self.notice)
        self.is_loading = True
        try:
            await self._refresh_products()
            self.notice = ""
        except SQLAlchemyError:
            self.notice = "Inventory could not be loaded. Please try again."
            self.notice_kind = "error"
            return rx.toast.error(self.notice)
        finally:
            self.is_loading = False
        return None

    async def begin_create(self) -> EventSpec | None:
        authorized, redirect_to = await self._authorize_inventory()
        if not authorized:
            return rx.redirect(redirect_to or "/login")
        self._reset_product_form()
        self.product_form_open = True
        return None

    async def edit_product(self, product_id: int) -> EventSpec | None:
        """Load an editable product only after checking the current DB role."""
        authorized, redirect_to = await self._authorize_inventory()
        if not authorized:
            return rx.redirect(redirect_to or "/login")
        try:
            async with SessionFactory() as session:
                product = await get_product(session, product_id=product_id)
                self.editing_product_id = product.id
                self.form_sku = product.sku
                self.form_name = product.name
                self.form_description = product.description or ""
                self.form_category = product.category or ""
                self.form_price_php = f"{product.price_centavos // 100}.{product.price_centavos % 100:02d}"
                self.form_stock = str(product.stock)
                self.form_stock_reason = ""
                self.form_low_stock_threshold = str(product.low_stock_threshold)
                self.form_over_stock_threshold = str(product.over_stock_threshold)
                self.form_is_active = product.is_active
                self.form_error = ""
                self.product_form_open = True
        except ProductNotFoundError as exc:
            self.notice = str(exc)
            self.notice_kind = "error"
            return rx.toast.error(self.notice)
        except SQLAlchemyError:
            self.notice = "Product could not be loaded. Please refresh inventory."
            self.notice_kind = "error"
            return rx.toast.error(self.notice)
        return None

    async def save_product(self) -> EventSpec | None:
        """Create or update a product, validating all client fields in the service."""
        authorized, redirect_to = await self._authorize_inventory()
        if not authorized:
            return rx.redirect(redirect_to or "/login")
        if not self.form_category.strip():
            self.form_error = "Choose a category for this product."
            self.notice = self.form_error
            self.notice_kind = "error"
            return rx.toast.error(self.form_error)
        self.is_saving = True
        self.form_error = ""
        committed = False
        movement_recorded = False
        notification_created = False
        try:
            price_centavos = parse_price_to_centavos(self.form_price_php)
            stock = parse_nonnegative_integer(self.form_stock, field_name="Stock")
            low_threshold = parse_nonnegative_integer(
                self.form_low_stock_threshold,
                field_name="Low-stock threshold",
            )
            over_threshold = parse_nonnegative_integer(
                self.form_over_stock_threshold,
                field_name="Over-stock threshold",
            )
            async with SessionFactory.begin() as session:
                principal = await require_role(
                    session,
                    client_token=self.router.session.client_token,
                    role="admin",
                )
                if self.editing_product_id is None:
                    product = await create_product(
                        session,
                        sku=self.form_sku,
                        name=self.form_name,
                        price_centavos=price_centavos,
                        stock=stock,
                        description=self.form_description,
                        category=self.form_category,
                        low_stock_threshold=low_threshold,
                        over_stock_threshold=over_threshold,
                    )
                    notification_created = bool(
                        await notify_admins_low_stock_transition(
                            session,
                            product=product,
                            previous_stock=None,
                            previous_threshold=None,
                            previous_active=False,
                        )
                    )
                    if stock > 0:
                        await record_stock_movement(
                            session,
                            product=product,
                            stock_before=0,
                            stock_after=stock,
                            reason=self.form_stock_reason,
                            movement_type="initial",
                            actor_user_id=principal.user_id,
                            actor_username=principal.username,
                        )
                        movement_recorded = True
                    success_message = "Product created."
                else:
                    existing_product = await get_product(
                        session,
                        product_id=self.editing_product_id,
                    )
                    previous_stock = existing_product.stock
                    previous_threshold = existing_product.low_stock_threshold
                    previous_active = existing_product.is_active
                    product = await update_product(
                        session,
                        product_id=self.editing_product_id,
                        sku=self.form_sku,
                        name=self.form_name,
                        price_centavos=price_centavos,
                        stock=stock,
                        description=self.form_description,
                        category=self.form_category,
                        low_stock_threshold=low_threshold,
                        over_stock_threshold=over_threshold,
                        is_active=self.form_is_active,
                    )
                    notification_created = bool(
                        await notify_admins_low_stock_transition(
                            session,
                            product=product,
                            previous_stock=previous_stock,
                            previous_threshold=previous_threshold,
                            previous_active=previous_active,
                        )
                    )
                    if previous_stock != product.stock:
                        await record_stock_movement(
                            session,
                            product=product,
                            stock_before=previous_stock,
                            stock_after=product.stock,
                            reason=self.form_stock_reason,
                            movement_type="adjustment",
                            actor_user_id=principal.user_id,
                            actor_username=principal.username,
                        )
                        movement_recorded = True
                    success_message = "Product updated."
            committed = True
            if movement_recorded or notification_created:
                await self._publish_stock_change()
            await self._refresh_products()
        except (AuthenticationRequired, AuthorizationDenied):
            self.products = []
            self._reset_product_form()
            self.product_form_open = False
            self.stock_editor_open = False
            self.stock_product_id = None
            self.auth_status = "anonymous"
            self.username = ""
            return rx.redirect("/login")
        except (ProductValidationError, DuplicateSKUError, ProductNotFoundError) as exc:
            self.form_error = str(exc)
            self.notice = self.form_error
            self.notice_kind = "error"
            return rx.toast.error(self.form_error)
        except StockMovementValidationError as exc:
            self.form_error = str(exc)
            self.notice = self.form_error
            self.notice_kind = "error"
            return rx.toast.error(self.form_error)
        except IntegrityError:
            self.form_error = "SKU is already in use."
            self.notice = self.form_error
            self.notice_kind = "error"
            return rx.toast.error(self.form_error)
        except SQLAlchemyError:
            self.form_error = (
                "Product saved, but inventory could not refresh. Use Refresh to reload."
                if committed
                else "Product could not be saved. Please try again."
            )
            self.notice = self.form_error
            self.notice_kind = "error"
            return rx.toast.error(self.form_error)
        finally:
            self.is_saving = False

        self._reset_product_form()
        self.product_form_open = False
        self.notice = success_message
        self.notice_kind = "success"
        return rx.toast.success(success_message)

    async def begin_stock_change(self, product_id: int) -> EventSpec | None:
        """Open a stock editor populated from the persistent product value."""
        authorized, redirect_to = await self._authorize_inventory()
        if not authorized:
            return rx.redirect(redirect_to or "/login")
        try:
            async with SessionFactory() as session:
                product = await get_product(session, product_id=product_id)
            self.stock_product_id = product_id
            self.stock_product_name = product.name
            self.stock_new_value = str(product.stock)
            self.stock_reason = ""
            self.stock_error = ""
            self.stock_editor_open = True
        except ProductNotFoundError as exc:
            self.notice = str(exc)
            self.notice_kind = "error"
            return rx.toast.error(self.notice)
        except SQLAlchemyError:
            self.notice = "Stock editor could not be opened. Please try again."
            self.notice_kind = "error"
            return rx.toast.error(self.notice)
        return None

    async def save_stock_change(self) -> EventSpec | None:
        """Persist a nonnegative whole-unit stock count through the service layer."""
        authorized, redirect_to = await self._authorize_inventory()
        if not authorized:
            return rx.redirect(redirect_to or "/login")
        if self.stock_product_id is None:
            self.stock_error = "Choose a product before changing stock."
            return rx.toast.error(self.stock_error)
        committed = False
        movement_recorded = False
        notification_created = False
        try:
            stock = parse_nonnegative_integer(
                self.stock_new_value,
                field_name="Stock",
            )
            async with SessionFactory.begin() as session:
                principal = await require_role(
                    session,
                    client_token=self.router.session.client_token,
                    role="admin",
                )
                existing_product = await get_product(
                    session,
                    product_id=self.stock_product_id,
                )
                previous_stock = existing_product.stock
                previous_threshold = existing_product.low_stock_threshold
                product = await set_product_stock(
                    session,
                    product_id=self.stock_product_id,
                    stock=stock,
                )
                notification_created = bool(
                    await notify_admins_low_stock_transition(
                        session,
                        product=product,
                        previous_stock=previous_stock,
                        previous_threshold=previous_threshold,
                    )
                )
                if previous_stock != product.stock:
                    await record_stock_movement(
                        session,
                        product=product,
                        stock_before=previous_stock,
                        stock_after=product.stock,
                        reason=self.stock_reason,
                        movement_type="adjustment",
                        actor_user_id=principal.user_id,
                        actor_username=principal.username,
                    )
                    movement_recorded = True
                product_name = product.name
            committed = True
            if movement_recorded or notification_created:
                await self._publish_stock_change()
            await self._refresh_products()
        except (AuthenticationRequired, AuthorizationDenied):
            self.products = []
            self._reset_product_form()
            self.product_form_open = False
            self.stock_editor_open = False
            self.stock_product_id = None
            self.auth_status = "anonymous"
            self.username = ""
            return rx.redirect("/login")
        except (ProductValidationError, ProductNotFoundError) as exc:
            self.stock_error = str(exc)
            self.notice = self.stock_error
            self.notice_kind = "error"
            return rx.toast.error(self.stock_error)
        except StockMovementValidationError as exc:
            self.stock_error = str(exc)
            self.notice = self.stock_error
            self.notice_kind = "error"
            return rx.toast.error(self.stock_error)
        except SQLAlchemyError:
            self.stock_error = (
                "Stock was saved, but inventory could not refresh. Use Refresh to reload."
                if committed
                else "Stock could not be updated. Please try again."
            )
            self.notice = self.stock_error
            self.notice_kind = "error"
            return rx.toast.error(self.stock_error)

        self.stock_editor_open = False
        self.stock_product_id = None
        self.notice = f"Stock updated for {product_name}."
        self.notice_kind = "success"
        return rx.toast.success(self.notice)

    async def _publish_stock_change(self) -> None:
        """Notify linked Admin views after the stock transaction has committed."""
        try:
            shared_state = await self.get_state(OrderInventorySyncState)
            await shared_state._publish_admin_change()
        except Exception:
            # The write is already committed; a missed notification is recoverable
            # with the History page's Refresh button.
            return

    async def confirm_remove(self, product_id: int) -> EventSpec | None:
        """Delete an unreferenced product or archive it to preserve order history."""
        authorized, redirect_to = await self._authorize_inventory()
        if not authorized:
            return rx.redirect(redirect_to or "/login")
        committed = False
        try:
            async with SessionFactory.begin() as session:
                product = await get_product(session, product_id=product_id)
                sku = product.sku
                removal = await remove_product(session, product_id=product_id)
            committed = True
            await self._refresh_products()
        except ProductNotFoundError as exc:
            self.notice = str(exc)
            self.notice_kind = "error"
            return rx.toast.error(self.notice)
        except SQLAlchemyError:
            self.notice = (
                "Product removal was saved, but inventory could not refresh. Use Refresh to reload."
                if committed
                else "Product could not be removed. Please try again."
            )
            self.notice_kind = "error"
            return rx.toast.error(self.notice)

        if removal == ProductRemoval.ARCHIVED:
            message = f"{sku} archived. Its order history was preserved."
        else:
            message = f"{sku} removed from inventory."
        self.notice = message
        self.notice_kind = "success"
        return rx.toast.success(message)

    async def logout(self) -> EventSpec:
        """Clear the synchronized inventory projection before revoking the session."""
        self.products = []
        self._reset_product_form()
        self.product_form_open = False
        self.stock_editor_open = False
        self.stock_product_id = None
        return await self._logout()

    # Form/input events only change this tab's unsaved presentation values; every
    # read, create, edit, stock update, and remove operation above is role-guarded.
    async def set_search_query(self, value: str) -> None:
        authorized, _ = await self._authorize_inventory()
        if not authorized:
            return
        self.search_query = value

    async def set_category_filter(self, value: str) -> None:
        authorized, _ = await self._authorize_inventory()
        if not authorized:
            return
        if value == "all":
            self.category_filter = ""
            return
        valid_categories = {category.casefold() for category in self.category_options}
        if value.casefold() in valid_categories:
            self.category_filter = value

    async def set_status_filter(self, value: str) -> None:
        authorized, _ = await self._authorize_inventory()
        if not authorized:
            return
        self.status_filter = value

    async def set_activity_filter(self, value: str) -> None:
        authorized, _ = await self._authorize_inventory()
        if not authorized:
            return
        self.activity_filter = value

    async def clear_inventory_filters(self) -> None:
        authorized, _ = await self._authorize_inventory()
        if not authorized:
            return
        self.search_query = ""
        self.category_filter = ""
        self.status_filter = "all"
        self.activity_filter = "active"

    async def set_form_sku(self, value: str) -> None:
        authorized, _ = await self._authorize_inventory()
        if not authorized:
            return
        self.form_sku = value

    async def set_form_name(self, value: str) -> None:
        authorized, _ = await self._authorize_inventory()
        if not authorized:
            return
        self.form_name = value

    async def set_form_description(self, value: str) -> None:
        authorized, _ = await self._authorize_inventory()
        if not authorized:
            return
        self.form_description = value

    async def set_form_category(self, value: str) -> None:
        authorized, _ = await self._authorize_inventory()
        if not authorized:
            return
        self.form_category = value

    async def set_form_price(self, value: str) -> None:
        authorized, _ = await self._authorize_inventory()
        if not authorized:
            return
        self.form_price_php = value

    async def set_form_stock(self, value: str) -> None:
        authorized, _ = await self._authorize_inventory()
        if not authorized:
            return
        self.form_stock = value

    async def set_form_stock_reason(self, value: str) -> None:
        authorized, _ = await self._authorize_inventory()
        if not authorized or value not in STOCK_CHANGE_REASON_OPTIONS:
            return
        self.form_stock_reason = value

    async def set_form_low_threshold(self, value: str) -> None:
        authorized, _ = await self._authorize_inventory()
        if not authorized:
            return
        self.form_low_stock_threshold = value

    async def set_form_over_threshold(self, value: str) -> None:
        authorized, _ = await self._authorize_inventory()
        if not authorized:
            return
        self.form_over_stock_threshold = value

    async def set_form_is_active(self, value: bool) -> None:
        authorized, _ = await self._authorize_inventory()
        if not authorized:
            return
        self.form_is_active = value

    async def set_stock_new_value(self, value: str) -> None:
        authorized, _ = await self._authorize_inventory()
        if not authorized:
            return
        self.stock_new_value = value

    async def set_stock_reason(self, value: str) -> None:
        authorized, _ = await self._authorize_inventory()
        if not authorized or value not in STOCK_CHANGE_REASON_OPTIONS:
            return
        self.stock_reason = value

    async def close_product_form(self) -> None:
        authorized, _ = await self._authorize_inventory()
        if not authorized:
            return
        self.product_form_open = False
        self._reset_product_form()

    async def set_product_form_open(self, is_open: bool) -> None:
        """Keep the controlled product dialog and its form state in sync."""
        authorized, _ = await self._authorize_inventory()
        if not authorized:
            return
        self.product_form_open = is_open
        if not is_open:
            self._reset_product_form()

    async def close_stock_editor(self) -> None:
        authorized, _ = await self._authorize_inventory()
        if not authorized:
            return
        self.stock_editor_open = False
        self.stock_product_id = None
        self.stock_error = ""
        self.stock_reason = ""
