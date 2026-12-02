"""Admin supplier directory and stock receiving page."""

from __future__ import annotations

import reflex as rx

from inventory_order.components.layout import app_header, app_toast_provider, loading_shell
from inventory_order.state.suppliers import (
    ProductChoice,
    ReceiptRow,
    ReceivingDraftRow,
    SupplierChoice,
    SupplierRow,
    SupplierState,
)


def _supplier_option(option: SupplierChoice) -> rx.Component:
    return rx.select.item(option.label, value=option.value)


def _product_option(option: ProductChoice) -> rx.Component:
    return rx.select.item(option.label, value=option.value)


def _supplier_card(supplier: SupplierRow) -> rx.Component:
    return rx.card(
        rx.vstack(
            rx.heading(
                supplier.name,
                size="3",
                width="100%",
                text_align="center",
            ),
            rx.hstack(
                rx.cond(
                    supplier.is_active,
                    rx.badge("Active", color_scheme="green", variant="soft"),
                    rx.badge("Inactive", color_scheme="gray", variant="soft"),
                ),
                justify="center",
                width="100%",
            ),
            rx.vstack(
                rx.cond(
                    supplier.contact_name != "",
                    rx.text("Contact: ", supplier.contact_name, size="2"),
                    rx.fragment(),
                ),
                rx.cond(
                    supplier.email != "",
                    rx.text(supplier.email, size="2", color="gray"),
                    rx.fragment(),
                ),
                rx.cond(
                    supplier.phone != "",
                    rx.text(supplier.phone, size="2", color="gray"),
                    rx.fragment(),
                ),
                rx.cond(
                    supplier.notes != "",
                    rx.text(supplier.notes, size="2", color="gray"),
                    rx.fragment(),
                ),
                align="start",
                spacing="1",
                width="100%",
            ),
            rx.hstack(
                rx.spacer(),
                rx.button(
                    rx.cond(supplier.is_active, "Deactivate", "Reactivate"),
                    on_click=SupplierState.toggle_supplier(supplier.id, ~supplier.is_active),
                    variant="soft",
                ),
                width="100%",
            ),
            width="100%",
            spacing="2",
        ),
        width="100%",
    )


def _draft_item_row(item: ReceivingDraftRow) -> rx.Component:
    return rx.hstack(
        rx.vstack(
            rx.text(item.name, weight="medium"),
            rx.text("SKU: ", item.sku, size="1", color="gray"),
            align="start",
            spacing="1",
        ),
        rx.spacer(),
        rx.badge(item.quantity, " units", color_scheme="indigo", variant="soft"),
        rx.button(
            "Remove",
            on_click=SupplierState.remove_receiving_item(item.product_id),
            color_scheme="red",
            variant="ghost",
            disabled=SupplierState.is_saving,
        ),
        width="100%",
        align="center",
        wrap="wrap",
    )


def _receipt_card(receipt: ReceiptRow) -> rx.Component:
    return rx.card(
        rx.vstack(
            rx.vstack(
                rx.heading(
                    receipt.supplier_name,
                    size="4",
                    width="100%",
                    text_align="center",
                ),
                rx.text(
                    "Receipt ",
                    receipt.receipt_number,
                    size="2",
                    color="gray",
                    width="100%",
                    text_align="center",
                ),
                width="100%",
                align="center",
                spacing="1",
            ),
            rx.hstack(
                rx.spacer(),
                rx.badge(receipt.reference_number, color_scheme="gray", variant="soft"),
                width="100%",
            ),
            rx.text(receipt.items_summary, white_space="pre-wrap", width="100%"),
            rx.cond(
                receipt.notes != "",
                rx.text("Notes: ", receipt.notes, size="2", color="gray"),
                rx.fragment(),
            ),
            rx.hstack(
                rx.text("Received by ", receipt.received_by, size="1", color="gray"),
                rx.spacer(),
                rx.text(receipt.received_at, size="1", color="gray"),
                width="100%",
                wrap="wrap",
            ),
            width="100%",
            align="start",
            spacing="3",
        ),
        width="100%",
    )


def _supplier_form() -> rx.Component:
    return rx.card(
        rx.vstack(
            rx.heading(
                "Add supplier",
                size="5",
                width="100%",
                text_align="center",
            ),
            rx.vstack(
                rx.el.label("Supplier name", html_for="supplier-name", class_name="form-label"),
                rx.input(
                    id="supplier-name",
                    aria_label="Supplier name",
                    value=SupplierState.supplier_name,
                    on_change=SupplierState.set_supplier_name,
                    max_length=120,
                    placeholder="e.g. Manila Rice Trading",
                    width="100%",
                ),
                width="100%",
                align="start",
                spacing="1",
            ),
            rx.grid(
                rx.vstack(
                    rx.el.label("Contact person", html_for="supplier-contact", class_name="form-label"),
                    rx.input(
                        id="supplier-contact",
                        aria_label="Supplier contact person",
                        value=SupplierState.supplier_contact_name,
                        on_change=SupplierState.set_supplier_contact_name,
                        max_length=120,
                        placeholder="Optional",
                        width="100%",
                    ),
                    width="100%",
                    align="start",
                    spacing="1",
                ),
                rx.vstack(
                    rx.el.label("Phone", html_for="supplier-phone", class_name="form-label"),
                    rx.input(
                        id="supplier-phone",
                        aria_label="Supplier phone",
                        value=SupplierState.supplier_phone,
                        on_change=SupplierState.set_supplier_phone,
                        max_length=40,
                        placeholder="Optional",
                        width="100%",
                    ),
                    width="100%",
                    align="start",
                    spacing="1",
                ),
                rx.vstack(
                    rx.el.label("Email", html_for="supplier-email", class_name="form-label"),
                    rx.input(
                        id="supplier-email",
                        aria_label="Supplier email",
                        value=SupplierState.supplier_email,
                        on_change=SupplierState.set_supplier_email,
                        max_length=255,
                        type="email",
                        placeholder="Optional",
                        width="100%",
                    ),
                    width="100%",
                    align="start",
                    spacing="1",
                ),
                columns={"initial": "1"},
                spacing="3",
                width="100%",
            ),
            rx.vstack(
                rx.el.label("Notes", html_for="supplier-notes", class_name="form-label"),
                rx.text_area(
                    id="supplier-notes",
                    aria_label="Supplier notes",
                    value=SupplierState.supplier_notes,
                    on_change=SupplierState.set_supplier_notes,
                    max_length=2000,
                    placeholder="Optional supplier details",
                    rows="3",
                    width="100%",
                ),
                width="100%",
                align="start",
                spacing="1",
            ),
            rx.cond(
                SupplierState.supplier_error != "",
                rx.text(SupplierState.supplier_error, color="red", role="alert"),
                rx.fragment(),
            ),
            rx.button(
                rx.cond(SupplierState.is_saving, "Saving…", "Save supplier"),
                on_click=SupplierState.save_supplier,
                disabled=SupplierState.is_saving,
                width="100%",
            ),
            width="100%",
            align="start",
            spacing="4",
        ),
        width="100%",
    )


def _receiving_form() -> rx.Component:
    return rx.card(
        rx.vstack(
            rx.heading(
                "Receive supplier delivery",
                size="5",
                width="100%",
                text_align="center",
            ),
            rx.text(
                "Add one or more products. Stock, receipt lines, and stock history are saved together.",
                color="gray",
                size="2",
                width="100%",
                text_align="center",
            ),
            rx.vstack(
                rx.el.label("Supplier", html_for="receipt-supplier", class_name="form-label"),
                rx.select.root(
                    rx.select.trigger(placeholder="Select an active supplier", width="100%"),
                    rx.select.content(
                        rx.foreach(SupplierState.active_supplier_options, _supplier_option)
                    ),
                    value=SupplierState.selected_supplier_id,
                    on_change=SupplierState.set_selected_supplier_id,
                    width="100%",
                ),
                width="100%",
                align="start",
                spacing="1",
            ),
            rx.grid(
                rx.vstack(
                    rx.el.label("Product", html_for="receipt-product", class_name="form-label"),
                    rx.select.root(
                        rx.select.trigger(placeholder="Select an active product", width="100%"),
                        rx.select.content(
                            rx.foreach(SupplierState.product_options, _product_option)
                        ),
                        value=SupplierState.selected_product_id,
                        on_change=SupplierState.set_selected_product_id,
                        width="100%",
                    ),
                    width="100%",
                    align="start",
                    spacing="1",
                ),
                rx.vstack(
                    rx.el.label(
                        "Received quantity",
                        html_for="receipt-quantity",
                        class_name="form-label",
                    ),
                    rx.input(
                        id="receipt-quantity",
                        aria_label="Received quantity",
                        value=SupplierState.received_quantity,
                        on_change=SupplierState.set_received_quantity,
                        type="number",
                        min="1",
                        step="1",
                        width="100%",
                    ),
                    width="100%",
                    align="start",
                    spacing="1",
                ),
                columns={"initial": "1"},
                spacing="3",
                width="100%",
            ),
            rx.cond(
                SupplierState.product_options.length() == 0,
                rx.text(
                    "Add an active product in Inventory before receiving stock.",
                    color="gray",
                    size="1",
                ),
                rx.fragment(),
            ),
            rx.button(
                "Add product to delivery",
                on_click=SupplierState.add_receiving_item,
                variant="soft",
                disabled=SupplierState.is_saving,
                width="100%",
            ),
            rx.cond(
                SupplierState.draft_lines.length() == 0,
                    rx.text(
                        "No products added to this delivery yet.",
                        color="gray",
                        size="2",
                        class_name="app-empty-state",
                    ),
                rx.vstack(
                    rx.foreach(SupplierState.draft_lines, _draft_item_row),
                    width="100%",
                    spacing="2",
                ),
            ),
            rx.grid(
                rx.vstack(
                    rx.el.label(
                        "Supplier reference / invoice number",
                        html_for="receipt-reference",
                        class_name="form-label",
                    ),
                    rx.input(
                        id="receipt-reference",
                        aria_label="Supplier reference or invoice number",
                        value=SupplierState.reference_number,
                        on_change=SupplierState.set_reference_number,
                        max_length=100,
                        placeholder="Optional",
                        width="100%",
                    ),
                    width="100%",
                    align="start",
                    spacing="1",
                ),
                rx.vstack(
                    rx.el.label("Delivery notes", html_for="receipt-notes", class_name="form-label"),
                    rx.text_area(
                        id="receipt-notes",
                        aria_label="Delivery notes",
                        value=SupplierState.receipt_notes,
                        on_change=SupplierState.set_receipt_notes,
                        max_length=2000,
                        placeholder="Optional",
                        rows="2",
                        width="100%",
                    ),
                    width="100%",
                    align="start",
                    spacing="1",
                ),
                columns={"initial": "1"},
                spacing="3",
                width="100%",
            ),
            rx.cond(
                SupplierState.receipt_error != "",
                rx.text(SupplierState.receipt_error, color="red", role="alert"),
                rx.fragment(),
            ),
            rx.button(
                rx.cond(SupplierState.is_saving, "Saving delivery…", "Save delivery & update stock"),
                on_click=SupplierState.save_receipt,
                disabled=(
                    SupplierState.is_saving
                    | (SupplierState.draft_lines.length() == 0)
                    | (SupplierState.selected_supplier_id == "")
                ),
                width="100%",
            ),
            width="100%",
            align="start",
            spacing="4",
        ),
        width="100%",
    )


def suppliers_page() -> rx.Component:
    private_page = rx.vstack(
        app_toast_provider(),
        app_header(
            role="admin",
            active="suppliers",
            logout_handler=SupplierState.logout,
        ),
        rx.vstack(
            rx.vstack(
                rx.vstack(
                    rx.heading(
                        "Suppliers & receiving",
                        size="7",
                        width="100%",
                        text_align="center",
                    ),
                    rx.text(
                        "Maintain supplier contacts and record incoming stock deliveries.",
                        color="gray",
                        width="100%",
                        text_align="center",
                    ),
                    align="center",
                    spacing="1",
                    width="100%",
                ),
                rx.hstack(
                    rx.spacer(),
                    rx.button(
                        rx.cond(SupplierState.is_loading, "Refreshing…", "Refresh"),
                        on_click=SupplierState.refresh_page,
                        variant="soft",
                        disabled=SupplierState.is_loading | SupplierState.is_saving,
                    ),
                    width="100%",
                ),
                width="100%",
                spacing="3",
            ),
            rx.grid(
                rx.vstack(
                    _supplier_form(),
                    rx.vstack(
                        rx.heading(
                            "Supplier directory",
                            size="5",
                            width="100%",
                            text_align="center",
                        ),
                        rx.cond(
                            SupplierState.suppliers.length() == 0,
                            rx.card(
                                rx.text("No suppliers saved yet.", color="gray"),
                                width="100%",
                                class_name="app-empty-state",
                            ),
                            rx.vstack(
                                rx.foreach(SupplierState.suppliers, _supplier_card),
                                width="100%",
                                spacing="3",
                            ),
                        ),
                        width="100%",
                        align="start",
                        spacing="3",
                    ),
                    width="100%",
                    align="start",
                    spacing="4",
                ),
                _receiving_form(),
                columns={"initial": "1"},
                spacing="4",
                width="100%",
            ),
            rx.vstack(
                rx.heading(
                    "Recent receiving records",
                    size="5",
                    width="100%",
                    text_align="center",
                ),
                rx.cond(
                    SupplierState.receipts.length() == 0,
                    rx.center(
                        rx.text("No supplier deliveries recorded yet.", color="gray"),
                        min_height="10rem",
                        width="100%",
                        class_name="app-empty-state",
                    ),
                    rx.vstack(
                        rx.foreach(SupplierState.receipts, _receipt_card),
                        width="100%",
                        spacing="3",
                    ),
                ),
                width="100%",
                align="start",
                spacing="3",
            ),
            width="100%",
            max_width="48rem",
            margin_x="auto",
            padding={"initial": "1rem", "md": "2rem"},
            spacing="5",
            align="start",
        ),
        width="100%",
        min_height="100vh",
        spacing="0",
        align="start",
        class_name="app-page",
    )
    return rx.cond(
        SupplierState.auth_status == "checking",
        loading_shell("Checking Admin access…"),
        rx.cond(
            SupplierState.auth_status == "admin",
            private_page,
            rx.center(rx.text("Access denied. Redirecting…"), min_height="100vh"),
        ),
    )
