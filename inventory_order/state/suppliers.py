"""Role-protected supplier management and stock receiving state."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import reflex as rx
from reflex.event import EventSpec
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from inventory_order.db import SessionFactory
from inventory_order.models import Product
from inventory_order.services.authentication import (
    AuthenticationRequired,
    AuthorizationDenied,
    require_role,
)
from inventory_order.services.catalog import (
    ProductValidationError,
    list_products,
    parse_nonnegative_integer,
)
from inventory_order.services.receiving import (
    ReceiptRecord,
    ReceivingProductUnavailableError,
    ReceivingValidationError,
    StockCapacityExceededError,
    SupplierNotFoundError,
    SupplierValidationError,
    create_stock_receipt,
    create_supplier,
    list_recent_receipts,
    list_suppliers,
    set_supplier_active,
)
from inventory_order.state.auth import AuthState
from inventory_order.state.sync import OrderInventorySyncState


@dataclass(frozen=True, slots=True)
class SupplierRow:
    """Client-safe supplier directory entry."""

    id: int
    value: str
    name: str
    contact_name: str
    email: str
    phone: str
    notes: str
    is_active: bool


@dataclass(frozen=True, slots=True)
class SupplierChoice:
    """Active supplier select option."""

    value: str
    label: str


@dataclass(frozen=True, slots=True)
class ProductChoice:
    """Select option for active products."""

    value: str
    label: str


@dataclass(frozen=True, slots=True)
class ReceivingDraftRow:
    """A server-validated item in the current Admin's pending receipt form."""

    product_id: int
    sku: str
    name: str
    quantity: int


@dataclass(frozen=True, slots=True)
class ReceiptRow:
    """Display-ready immutable supplier receipt summary."""

    receipt_number: str
    supplier_name: str
    reference_number: str
    received_by: str
    received_at: str
    notes: str
    items_summary: str


def _format_timestamp(value: datetime) -> str:
    return value.strftime("%b %d, %Y %I:%M:%S %p UTC")


class SupplierState(AuthState):
    """Admin-only supplier directory and atomic multi-product receiving workflow."""

    suppliers: list[SupplierRow] = []
    product_options: list[ProductChoice] = []
    receipts: list[ReceiptRow] = []
    is_loading: bool = False
    is_saving: bool = False
    notice: str = ""
    notice_kind: str = "info"

    supplier_name: str = ""
    supplier_contact_name: str = ""
    supplier_email: str = ""
    supplier_phone: str = ""
    supplier_notes: str = ""
    supplier_error: str = ""

    selected_supplier_id: str = ""
    selected_product_id: str = ""
    received_quantity: str = "1"
    reference_number: str = ""
    receipt_notes: str = ""
    draft_lines: list[ReceivingDraftRow] = []
    receipt_error: str = ""
    _draft_quantities: dict[int, int] = {}

    @rx.var
    def active_supplier_options(self) -> list[SupplierChoice]:
        return [
            SupplierChoice(value=supplier.value, label=supplier.name)
            for supplier in self.suppliers
            if supplier.is_active
        ]

    async def _authorize_admin(self) -> tuple[bool, str | None]:
        """Recheck the persisted role and erase private projections on denial."""
        try:
            principal, redirect_to = await self._require_current_role("admin")
        except SQLAlchemyError:
            self.auth_status = "anonymous"
            self.username = ""
            principal, redirect_to = None, "/login"
        if principal is not None:
            return True, None
        self.suppliers = []
        self.product_options = []
        self.receipts = []
        self._draft_quantities = {}
        self.draft_lines = []
        return False, redirect_to or "/login"

    async def _refresh_data(self) -> None:
        """Load supplier choices, current products, and recent persisted receipts."""
        async with SessionFactory.begin() as session:
            await require_role(
                session,
                client_token=self.router.session.client_token,
                role="admin",
            )
            suppliers = await list_suppliers(session)
            products = await list_products(session)
            receipts = await list_recent_receipts(session)
        self.suppliers = [
            SupplierRow(
                id=supplier.id,
                value=str(supplier.id),
                name=supplier.name,
                contact_name=supplier.contact_name or "",
                email=supplier.email or "",
                phone=supplier.phone or "",
                notes=supplier.notes or "",
                is_active=supplier.is_active,
            )
            for supplier in suppliers
        ]
        self.product_options = [
            ProductChoice(
                value=str(product.id),
                label=f"{product.name} · SKU {product.sku} · stock {product.stock}",
            )
            for product in products
        ]
        self.receipts = [self._receipt_row(receipt) for receipt in receipts]

    @staticmethod
    def _receipt_row(receipt: ReceiptRecord) -> ReceiptRow:
        return ReceiptRow(
            receipt_number=receipt.receipt_number,
            supplier_name=receipt.supplier_name,
            reference_number=receipt.reference_number,
            received_by=receipt.received_by,
            received_at=_format_timestamp(receipt.received_at),
            notes=receipt.notes,
            items_summary=receipt.items_summary,
        )

    async def load_page(self) -> EventSpec | None:
        """Guard this Admin route and connect it to the shared inventory feed."""
        authorized, redirect_to = await self._authorize_admin()
        if not authorized:
            return rx.redirect(redirect_to or "/login")
        try:
            shared_state = await self.get_state(OrderInventorySyncState)
            if not await shared_state._link_admin_client():
                return rx.redirect("/login")
        except Exception:
            self.notice = "Live inventory updates could not be connected. Please reload."
            self.notice_kind = "warning"
        self.is_loading = True
        try:
            await self._refresh_data()
            self.notice = ""
        except (AuthenticationRequired, AuthorizationDenied):
            return rx.redirect("/login")
        except SQLAlchemyError:
            self.notice = "Supplier and receiving data could not be loaded. Please try again."
            self.notice_kind = "error"
            return rx.toast.error(self.notice)
        finally:
            self.is_loading = False
        return None

    async def refresh_page(self) -> EventSpec | None:
        """Refresh supplier and receipt data from the database."""
        return await self.load_page()

    async def save_supplier(self) -> EventSpec | None:
        """Create a supplier using validated server-side values."""
        authorized, redirect_to = await self._authorize_admin()
        if not authorized:
            return rx.redirect(redirect_to or "/login")
        self.supplier_error = ""
        self.is_saving = True
        committed = False
        try:
            async with SessionFactory.begin() as session:
                await require_role(
                    session,
                    client_token=self.router.session.client_token,
                    role="admin",
                )
                supplier = await create_supplier(
                    session,
                    name=self.supplier_name,
                    contact_name=self.supplier_contact_name,
                    email=self.supplier_email,
                    phone=self.supplier_phone,
                    notes=self.supplier_notes,
                )
                supplier_id = supplier.id
            committed = True
            self.selected_supplier_id = str(supplier_id)
            await self._refresh_data()
        except (AuthenticationRequired, AuthorizationDenied):
            self.suppliers = []
            return rx.redirect("/login")
        except SupplierValidationError as exc:
            self.supplier_error = str(exc)
            return rx.toast.error(self.supplier_error)
        except IntegrityError:
            self.supplier_error = "A supplier with that name already exists."
            return rx.toast.error(self.supplier_error)
        except SQLAlchemyError:
            if committed:
                self.supplier_name = ""
                self.supplier_contact_name = ""
                self.supplier_email = ""
                self.supplier_phone = ""
                self.supplier_notes = ""
                self.notice = "Supplier saved, but the page could not refresh. Use Refresh to reload."
                self.notice_kind = "warning"
                return rx.toast.warning(self.notice)
            self.supplier_error = "Supplier could not be saved. Please try again."
            return rx.toast.error(self.supplier_error)
        finally:
            self.is_saving = False

        self.supplier_name = ""
        self.supplier_contact_name = ""
        self.supplier_email = ""
        self.supplier_phone = ""
        self.supplier_notes = ""
        self.notice = "Supplier saved."
        self.notice_kind = "success"
        return rx.toast.success(self.notice)

    async def toggle_supplier(self, supplier_id: int, is_active: bool) -> EventSpec | None:
        """Deactivate/reactivate a supplier without deleting its receipt history."""
        authorized, redirect_to = await self._authorize_admin()
        if not authorized:
            return rx.redirect(redirect_to or "/login")
        committed = False
        try:
            async with SessionFactory.begin() as session:
                await require_role(
                    session,
                    client_token=self.router.session.client_token,
                    role="admin",
                )
                supplier = await set_supplier_active(
                    session,
                    supplier_id=supplier_id,
                    is_active=is_active,
                )
                supplier_name = supplier.name
            committed = True
            await self._refresh_data()
        except (AuthenticationRequired, AuthorizationDenied):
            self.suppliers = []
            return rx.redirect("/login")
        except (SupplierValidationError, SupplierNotFoundError) as exc:
            self.notice = str(exc)
            self.notice_kind = "error"
            return rx.toast.error(self.notice)
        except SQLAlchemyError:
            self.notice = (
                f"{supplier_name} status changed, but the list could not refresh. Use Refresh."
                if committed
                else "Supplier status could not be updated. Please try again."
            )
            self.notice_kind = "warning" if committed else "error"
            return rx.toast.warning(self.notice) if committed else rx.toast.error(self.notice)

        if not is_active and self.selected_supplier_id == str(supplier_id):
            self.selected_supplier_id = ""
        self.notice = f"{supplier_name} {'activated' if is_active else 'deactivated'}."
        self.notice_kind = "success"
        return rx.toast.success(self.notice)

    async def add_receiving_item(self) -> EventSpec | None:
        """Add a persisted active product and validated quantity to the draft."""
        authorized, redirect_to = await self._authorize_admin()
        if not authorized:
            return rx.redirect(redirect_to or "/login")
        self.receipt_error = ""
        try:
            product_id = int(self.selected_product_id)
            quantity = parse_nonnegative_integer(
                self.received_quantity,
                field_name="Received quantity",
            )
            if quantity < 1:
                raise ReceivingValidationError("Received quantity must be at least 1.")
            async with SessionFactory.begin() as session:
                await require_role(
                    session,
                    client_token=self.router.session.client_token,
                    role="admin",
                )
                product = await session.get(Product, product_id)
                if product is None or not product.is_active:
                    raise ReceivingProductUnavailableError(
                        "Choose an active product from inventory."
                    )
                combined_quantity = self._draft_quantities.get(product_id, 0) + quantity
                if combined_quantity > (1 << 63) - 1:
                    raise ReceivingValidationError(
                        "Received quantity exceeds the supported maximum."
                    )
                self._draft_quantities[product_id] = combined_quantity
                refreshed_lines: list[ReceivingDraftRow] = []
                for draft_product_id in sorted(self._draft_quantities):
                    draft_product = await session.get(Product, draft_product_id)
                    if draft_product is None or not draft_product.is_active:
                        continue
                    refreshed_lines.append(
                        ReceivingDraftRow(
                            product_id=draft_product_id,
                            sku=draft_product.sku,
                            name=draft_product.name,
                            quantity=self._draft_quantities[draft_product_id],
                        )
                    )
                self.draft_lines = refreshed_lines
        except (AuthenticationRequired, AuthorizationDenied):
            self.suppliers = []
            self.product_options = []
            self.draft_lines = []
            self._draft_quantities = {}
            return rx.redirect("/login")
        except (ProductValidationError, ReceivingValidationError, ReceivingProductUnavailableError) as exc:
            self.receipt_error = str(exc)
            return rx.toast.error(self.receipt_error)
        except ValueError:
            self.receipt_error = "Choose a valid product and quantity."
            return rx.toast.error(self.receipt_error)
        except SQLAlchemyError:
            self.receipt_error = "Product could not be added to the delivery. Please retry."
            return rx.toast.error(self.receipt_error)

        self.selected_product_id = ""
        self.received_quantity = "1"
        return rx.toast.success("Product added to this delivery.")

    async def remove_receiving_item(self, product_id: int) -> None:
        """Remove one item from the server-side draft."""
        authorized, _ = await self._authorize_admin()
        if not authorized:
            return
        self._draft_quantities.pop(product_id, None)
        try:
            async with SessionFactory.begin() as session:
                await require_role(
                    session,
                    client_token=self.router.session.client_token,
                    role="admin",
                )
                products = {
                    product.id: product
                    for product in await list_products(session)
                }
            self.draft_lines = [
                ReceivingDraftRow(
                    product_id=draft_product_id,
                    sku=products[draft_product_id].sku,
                    name=products[draft_product_id].name,
                    quantity=quantity,
                )
                for draft_product_id, quantity in sorted(self._draft_quantities.items())
                if draft_product_id in products
            ]
        except SQLAlchemyError:
            self.receipt_error = "Delivery draft could not be refreshed. Please reload."

    async def save_receipt(self) -> EventSpec | None:
        """Commit receipt, line snapshots, stock additions, and audit rows atomically."""
        if self.is_saving:
            return rx.toast.warning("This delivery is already being saved.")
        authorized, redirect_to = await self._authorize_admin()
        if not authorized:
            return rx.redirect(redirect_to or "/login")
        self.receipt_error = ""
        self.is_saving = True
        try:
            try:
                supplier_id = int(self.selected_supplier_id)
            except ValueError:
                self.receipt_error = "Select an active supplier before saving the delivery."
                return rx.toast.error(self.receipt_error)
            async with SessionFactory.begin() as session:
                principal = await require_role(
                    session,
                    client_token=self.router.session.client_token,
                    role="admin",
                )
                receipt = await create_stock_receipt(
                    session,
                    supplier_id=supplier_id,
                    quantities=self._draft_quantities,
                    actor_user_id=principal.user_id,
                    actor_username=principal.username,
                    reference_number=self.reference_number,
                    notes=self.receipt_notes,
                )
                receipt_number = receipt.receipt_number
        except (AuthenticationRequired, AuthorizationDenied):
            self.suppliers = []
            self.product_options = []
            self.receipts = []
            self._draft_quantities = {}
            self.draft_lines = []
            return rx.redirect("/login")
        except (
            ReceivingValidationError,
            SupplierNotFoundError,
            ReceivingProductUnavailableError,
            StockCapacityExceededError,
        ) as exc:
            self.receipt_error = str(exc)
            return rx.toast.error(self.receipt_error)
        except SQLAlchemyError:
            self.receipt_error = (
                "Delivery result could not be confirmed. Refresh recent records before retrying."
            )
            return rx.toast.error(self.receipt_error)
        finally:
            self.is_saving = False

        # Signal only after the transaction commits; other Admin pages requery the DB.
        try:
            shared_state = await self.get_state(OrderInventorySyncState)
            await shared_state._publish_admin_change()
        except Exception:
            pass
        self._draft_quantities = {}
        self.draft_lines = []
        self.reference_number = ""
        self.receipt_notes = ""
        self.selected_product_id = ""
        self.received_quantity = "1"
        try:
            await self._refresh_data()
        except (AuthenticationRequired, AuthorizationDenied):
            self.suppliers = []
            self.product_options = []
            self.receipts = []
            return rx.redirect("/login")
        except SQLAlchemyError:
            self.notice = (
                f"Receipt {receipt_number} was saved and stock was updated, "
                "but the page could not refresh. Use Refresh to reload."
            )
            self.notice_kind = "warning"
            return rx.toast.warning(self.notice)
        self.notice = f"Receipt {receipt_number} saved; inventory stock was updated."
        self.notice_kind = "success"
        return rx.toast.success(self.notice)

    async def set_supplier_name(self, value: str) -> None:
        if (await self._authorize_admin())[0]:
            self.supplier_name = value

    async def set_supplier_contact_name(self, value: str) -> None:
        if (await self._authorize_admin())[0]:
            self.supplier_contact_name = value

    async def set_supplier_email(self, value: str) -> None:
        if (await self._authorize_admin())[0]:
            self.supplier_email = value

    async def set_supplier_phone(self, value: str) -> None:
        if (await self._authorize_admin())[0]:
            self.supplier_phone = value

    async def set_supplier_notes(self, value: str) -> None:
        if (await self._authorize_admin())[0]:
            self.supplier_notes = value

    async def set_selected_supplier_id(self, value: str) -> None:
        if (await self._authorize_admin())[0]:
            self.selected_supplier_id = value

    async def set_selected_product_id(self, value: str) -> None:
        if (await self._authorize_admin())[0]:
            self.selected_product_id = value

    async def set_received_quantity(self, value: str) -> None:
        if (await self._authorize_admin())[0]:
            self.received_quantity = value

    async def set_reference_number(self, value: str) -> None:
        if (await self._authorize_admin())[0]:
            self.reference_number = value

    async def set_receipt_notes(self, value: str) -> None:
        if (await self._authorize_admin())[0]:
            self.receipt_notes = value

    async def logout(self) -> EventSpec:
        """Clear supplier and delivery draft data before revoking the Admin session."""
        self.suppliers = []
        self.product_options = []
        self.receipts = []
        self._draft_quantities = {}
        self.draft_lines = []
        return await self._logout()
