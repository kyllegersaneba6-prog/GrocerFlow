"""Responsive Admin inventory management page."""

from __future__ import annotations

from typing import Any

import reflex as rx

from inventory_order.components.layout import app_header, loading_shell
from inventory_order.services.catalog import MAX_STORED_INTEGER
from inventory_order.state.inventory import InventoryRow, InventoryState

_MAX_PRICE_PHP = (
    f"{MAX_STORED_INTEGER // 100}.{MAX_STORED_INTEGER % 100:02d}"
)


def _stock_badge(product: InventoryRow) -> rx.Component:
    return rx.cond(
        product.stock_status == "out_of_stock",
        rx.badge(product.status_label, color_scheme="red"),
        rx.cond(
            product.stock_status == "low_stock",
            rx.badge(product.status_label, color_scheme="orange"),
            rx.cond(
                product.stock_status == "over_stock",
                rx.badge(product.status_label, color_scheme="blue"),
                rx.badge(product.status_label, color_scheme="green"),
            ),
        ),
    )


def _product_card(product: InventoryRow) -> rx.Component:
    return rx.card(
        rx.vstack(
            rx.hstack(
                rx.vstack(
                    rx.heading(product.name, size="4"),
                    rx.text("SKU: ", product.sku, size="2", color="gray"),
                    align="start",
                    spacing="1",
                ),
                rx.spacer(),
                _stock_badge(product),
                rx.cond(
                    product.is_active,
                    rx.badge("Active", color_scheme="green", variant="soft"),
                    rx.badge("Archived", color_scheme="gray", variant="soft"),
                ),
                width="100%",
                align="start",
                wrap="wrap",
            ),
            rx.cond(
                product.description != "",
                rx.text(product.description, color="gray", width="100%"),
                rx.fragment(),
            ),
            rx.hstack(
                rx.text(
                    "Category: ",
                    rx.cond(product.category == "", "—", product.category),
                ),
                rx.spacer(),
                rx.text("Price: ", product.price_display, weight="bold"),
                width="100%",
                wrap="wrap",
            ),
            rx.hstack(
                rx.heading(product.stock, size="6"),
                rx.text("units available"),
                rx.spacer(),
                rx.text(
                    "Low ≤ ",
                    product.low_stock_threshold,
                    " · Over ≥ ",
                    product.over_stock_threshold,
                    size="1",
                    color="gray",
                ),
                width="100%",
                align="center",
                wrap="wrap",
            ),
            rx.hstack(
                rx.button(
                    "Edit",
                    on_click=InventoryState.edit_product(product.id),
                    variant="soft",
                    disabled=InventoryState.is_saving | InventoryState.is_loading,
                ),
                rx.button(
                    "Change stock",
                    on_click=InventoryState.begin_stock_change(product.id),
                    variant="soft",
                    disabled=InventoryState.is_saving | InventoryState.is_loading,
                ),
                rx.alert_dialog.root(
                    rx.alert_dialog.trigger(
                        rx.button(
                            "Remove",
                            color_scheme="red",
                            variant="soft",
                            disabled=InventoryState.is_saving | InventoryState.is_loading,
                        )
                    ),
                    rx.alert_dialog.content(
                        rx.alert_dialog.title("Remove this product?"),
                        rx.alert_dialog.description(
                            "Products referenced by an order are archived so the order history remains intact. Products without order history are permanently deleted."
                        ),
                        rx.hstack(
                            rx.alert_dialog.cancel(
                                rx.button("Cancel", variant="soft")
                            ),
                            rx.alert_dialog.action(
                                rx.button(
                                    "Confirm remove",
                                    color_scheme="red",
                                    on_click=InventoryState.confirm_remove(product.id),
                                    disabled=InventoryState.is_saving,
                                )
                            ),
                            justify="end",
                            spacing="3",
                        ),
                        max_width="30rem",
                    ),
                ),
                width="100%",
                wrap="wrap",
                spacing="2",
            ),
            width="100%",
            align="start",
            spacing="3",
        ),
        width="100%",
    )


def _restock_alert(product: InventoryRow) -> rx.Component:
    return rx.hstack(
        rx.vstack(
            rx.hstack(
                rx.heading(product.name, size="3"),
                _stock_badge(product),
                align="center",
                wrap="wrap",
                spacing="2",
            ),
            rx.text("SKU: ", product.sku, size="2", color="gray"),
            rx.text(
                "On hand: ",
                product.stock,
                " · Suggested target: ",
                product.restock_target_quantity,
                " units",
                size="2",
            ),
            align="start",
            spacing="1",
        ),
        rx.spacer(),
        rx.cond(
            product.suggested_restock_quantity > 0,
            rx.badge(
                "Add ",
                product.suggested_restock_quantity,
                " units",
                color_scheme="orange",
            ),
            rx.badge("Review thresholds", color_scheme="red"),
        ),
        rx.button(
            "Adjust stock",
            on_click=InventoryState.begin_stock_change(product.id),
            variant="soft",
        ),
        width="100%",
        align="center",
        wrap="wrap",
        spacing="3",
    )


def _restock_alerts() -> rx.Component:
    return rx.cond(
        InventoryState.live_restock_alerts.length() > 0,
        rx.card(
            rx.vstack(
                rx.hstack(
                    rx.vstack(
                        rx.heading("Restock alerts", size="4"),
                        rx.text(
                            "Active products at or below their low-stock threshold.",
                            size="2",
                            color="gray",
                        ),
                        align="start",
                        spacing="1",
                    ),
                    rx.spacer(),
                    rx.badge(
                        InventoryState.live_restock_alerts.length(),
                        " to review",
                        color_scheme="orange",
                    ),
                    width="100%",
                    align="center",
                    wrap="wrap",
                ),
                rx.text(
                    "Suggested amount brings stock to twice the low-stock threshold, "
                    "capped one unit below the overstock threshold.",
                    size="1",
                    color="gray",
                ),
                rx.foreach(InventoryState.live_restock_alerts, _restock_alert),
                width="100%",
                align="start",
                spacing="3",
            ),
            width="100%",
        ),
        rx.fragment(),
    )


def _field(
    label: str,
    *,
    input_name: str,
    value: Any,
    on_change: Any,
    input_type: str = "text",
    placeholder: str = "",
    min_value: str | None = None,
    max_value: str | None = None,
    step: str | None = None,
) -> rx.Component:
    return rx.vstack(
        rx.el.label(
            label,
            html_for=f"product-{input_name}",
            class_name="form-label",
        ),
        rx.input(
            id=f"product-{input_name}",
            name=input_name,
            aria_label=label,
            value=value,
            on_change=on_change,
            type=input_type,
            placeholder=placeholder,
            required=True,
            min=min_value,
            max=max_value,
            step=step,
            width="100%",
        ),
        width="100%",
        align="start",
        spacing="1",
    )


def _product_form() -> rx.Component:
    return rx.card(
        rx.vstack(
            rx.hstack(
                rx.heading(
                    rx.cond(
                        InventoryState.editing_product_id == None,
                        "Add product",
                        "Edit product",
                    ),
                    size="5",
                ),
                rx.spacer(),
                rx.button(
                    "Close",
                    on_click=InventoryState.close_product_form,
                    variant="ghost",
                    disabled=InventoryState.is_saving,
                ),
                width="100%",
            ),
            rx.grid(
                _field(
                    "SKU",
                    input_name="sku",
                    value=InventoryState.form_sku,
                    on_change=InventoryState.set_form_sku,
                    placeholder="e.g. NOTEBOOK-001",
                ),
                _field(
                    "Product name",
                    input_name="name",
                    value=InventoryState.form_name,
                    on_change=InventoryState.set_form_name,
                    placeholder="Product name",
                ),
                _field(
                    "Price (PHP)",
                    input_name="price",
                    value=InventoryState.form_price_php,
                    on_change=InventoryState.set_form_price,
                    input_type="number",
                    placeholder="0.00",
                    min_value="0",
                    max_value=_MAX_PRICE_PHP,
                    step="0.01",
                ),
                _field(
                    "Stock (whole units)",
                    input_name="stock",
                    value=InventoryState.form_stock,
                    on_change=InventoryState.set_form_stock,
                    input_type="number",
                    placeholder="0",
                    min_value="0",
                    max_value=str(MAX_STORED_INTEGER),
                    step="1",
                ),
                _field(
                    "Low-stock threshold",
                    input_name="low_stock_threshold",
                    value=InventoryState.form_low_stock_threshold,
                    on_change=InventoryState.set_form_low_threshold,
                    input_type="number",
                    min_value="0",
                    max_value=str(MAX_STORED_INTEGER),
                    step="1",
                ),
                _field(
                    "Overstock threshold",
                    input_name="over_stock_threshold",
                    value=InventoryState.form_over_stock_threshold,
                    on_change=InventoryState.set_form_over_threshold,
                    input_type="number",
                    min_value="1",
                    max_value=str(MAX_STORED_INTEGER),
                    step="1",
                ),
                _field(
                    "Category (optional)",
                    input_name="category",
                    value=InventoryState.form_category,
                    on_change=InventoryState.set_form_category,
                    placeholder="Category",
                ),
                columns={"initial": "1", "sm": "2"},
                spacing="4",
                width="100%",
            ),
            rx.vstack(
                rx.el.label(
                    "Reason for stock change",
                    html_for="product-stock-reason",
                    class_name="form-label",
                ),
                rx.input(
                    id="product-stock-reason",
                    aria_label="Reason for stock change",
                    value=InventoryState.form_stock_reason,
                    on_change=InventoryState.set_form_stock_reason,
                    max_length=500,
                    placeholder="e.g. Initial stock, delivery received, or correction",
                    width="100%",
                ),
                rx.text(
                    "Required when the stock quantity changes.",
                    size="1",
                    color="gray",
                ),
                width="100%",
                align="start",
                spacing="1",
            ),
            rx.vstack(
                rx.el.label(
                    "Description (optional)",
                    html_for="product-description",
                    class_name="form-label",
                ),
                rx.text_area(
                    id="product-description",
                    name="description",
                    aria_label="Description (optional)",
                    value=InventoryState.form_description,
                    on_change=InventoryState.set_form_description,
                    placeholder="Product details",
                    rows="3",
                    width="100%",
                ),
                width="100%",
                align="start",
            ),
            rx.checkbox(
                "Product is active",
                checked=InventoryState.form_is_active,
                on_change=InventoryState.set_form_is_active,
            ),
            rx.cond(
                InventoryState.form_error != "",
                rx.text(InventoryState.form_error, color="red", role="alert"),
                rx.fragment(),
            ),
            rx.hstack(
                rx.button(
                    rx.cond(InventoryState.is_saving, "Saving…", "Save product"),
                    on_click=InventoryState.save_product,
                    disabled=InventoryState.is_saving,
                ),
                rx.button(
                    "Cancel",
                    on_click=InventoryState.close_product_form,
                    variant="soft",
                    disabled=InventoryState.is_saving,
                ),
                spacing="3",
            ),
            width="100%",
            align="start",
            spacing="4",
        ),
        width="100%",
    )


def _stock_editor() -> rx.Component:
    return rx.card(
        rx.vstack(
            rx.heading("Change stock", size="5"),
            rx.text("Product: ", InventoryState.stock_product_name),
            rx.el.label(
                "New available quantity (whole units)",
                html_for="new-stock-quantity",
                class_name="form-label",
            ),
            rx.input(
                id="new-stock-quantity",
                aria_label="New stock quantity",
                value=InventoryState.stock_new_value,
                on_change=InventoryState.set_stock_new_value,
                type="number",
                min="0",
                max=str(MAX_STORED_INTEGER),
                step="1",
                width="100%",
            ),
            rx.vstack(
                rx.el.label(
                    "Reason for stock change",
                    html_for="stock-change-reason",
                    class_name="form-label",
                ),
                rx.input(
                    id="stock-change-reason",
                    aria_label="Reason for stock change",
                    value=InventoryState.stock_reason,
                    on_change=InventoryState.set_stock_reason,
                    max_length=500,
                    placeholder="e.g. Delivery received, damaged goods, or correction",
                    width="100%",
                ),
                rx.text(
                    "Required if the new quantity differs from the current stock.",
                    size="1",
                    color="gray",
                ),
                width="100%",
                align="start",
                spacing="1",
            ),
            rx.cond(
                InventoryState.stock_error != "",
                rx.text(InventoryState.stock_error, color="red", role="alert"),
                rx.fragment(),
            ),
            rx.hstack(
                rx.button(
                    rx.cond(InventoryState.is_saving, "Saving…", "Save stock"),
                    on_click=InventoryState.save_stock_change,
                    disabled=InventoryState.is_saving,
                ),
                rx.button(
                    "Cancel",
                    on_click=InventoryState.close_stock_editor,
                    variant="soft",
                    disabled=InventoryState.is_saving,
                ),
                spacing="3",
            ),
            width="100%",
            align="start",
            spacing="3",
        ),
        max_width="34rem",
        width="100%",
    )


def inventory_page() -> rx.Component:
    private_inventory = rx.vstack(
        rx.toast.provider(),
        app_header(role="admin", active="inventory", logout_handler=InventoryState.logout),
        rx.vstack(
            rx.hstack(
                rx.vstack(
                    rx.heading("Inventory", size="7"),
                    rx.text(
                        "Manage products, PHP prices, stock, and archive status.",
                        color="gray",
                    ),
                    align="start",
                    spacing="1",
                ),
                width="100%",
                wrap="wrap",
                align="center",
            ),
            rx.cond(
                InventoryState.notice != "",
                rx.text(
                    InventoryState.notice,
                    color=rx.cond(InventoryState.notice_kind == "error", "red", "green"),
                    role="status",
                    width="100%",
                ),
                rx.fragment(),
            ),
            _restock_alerts(),
            rx.grid(
                rx.input(
                    aria_label="Search inventory",
                    placeholder="Search SKU, name, category, or description",
                    value=InventoryState.search_query,
                    on_change=InventoryState.set_search_query,
                    width="100%",
                ),
                rx.select.root(
                    rx.select.trigger(placeholder="Stock status", width="100%"),
                    rx.select.content(
                        rx.select.item("All stock statuses", value="all"),
                        rx.select.item("Out of stock", value="out_of_stock"),
                        rx.select.item("Low stock", value="low_stock"),
                        rx.select.item("Normal", value="normal"),
                        rx.select.item("Overstock", value="over_stock"),
                    ),
                    value=InventoryState.status_filter,
                    on_change=InventoryState.set_status_filter,
                    width="100%",
                ),
                rx.select.root(
                    rx.select.trigger(placeholder="Product status", width="100%"),
                    rx.select.content(
                        rx.select.item("Active products", value="active"),
                        rx.select.item("Archived products", value="archived"),
                        rx.select.item("All products", value="all"),
                    ),
                    value=InventoryState.activity_filter,
                    on_change=InventoryState.set_activity_filter,
                    width="100%",
                ),
                rx.button(
                    "Add product",
                    on_click=InventoryState.begin_create,
                    disabled=InventoryState.is_saving | InventoryState.is_loading,
                    width="100%",
                ),
                rx.button(
                    rx.cond(InventoryState.is_loading, "Refreshing…", "Refresh"),
                    on_click=InventoryState.load_inventory,
                    variant="soft",
                    disabled=InventoryState.is_saving | InventoryState.is_loading,
                    width="100%",
                ),
                columns={"initial": "1", "sm": "2", "xl": "5"},
                spacing="3",
                width="100%",
            ),
            rx.cond(InventoryState.product_form_open, _product_form(), rx.fragment()),
            rx.cond(InventoryState.stock_editor_open, _stock_editor(), rx.fragment()),
            rx.cond(
                InventoryState.is_loading,
                rx.center(
                    rx.vstack(
                        rx.spinner(),
                        rx.text("Loading inventory…", color="gray"),
                        align="center",
                        spacing="3",
                    ),
                    min_height="18rem",
                    width="100%",
                ),
                rx.cond(
                    InventoryState.live_filtered_products.length() == 0,
                    rx.center(
                        rx.vstack(
                            rx.heading(
                                rx.cond(
                                    InventoryState.products.length() == 0,
                                    "No inventory yet",
                                    "No products found",
                                ),
                                size="4",
                            ),
                            rx.text(
                                rx.cond(
                                    InventoryState.products.length() == 0,
                                    "Add your first product to begin managing stock.",
                                    "Try another search or filter to find a product.",
                                ),
                                color="gray",
                            ),
                            rx.cond(
                                InventoryState.products.length() == 0,
                                rx.button(
                                    "Add first product",
                                    on_click=InventoryState.begin_create,
                                    disabled=InventoryState.is_saving | InventoryState.is_loading,
                                ),
                                rx.fragment(),
                            ),
                            align="center",
                            spacing="3",
                        ),
                        width="100%",
                        min_height="18rem",
                        padding="2rem 1rem",
                    ),
                    rx.grid(
                        rx.foreach(InventoryState.live_filtered_products, _product_card),
                        columns={"initial": "1", "md": "2", "xl": "3"},
                        spacing="4",
                        width="100%",
                    ),
                ),
            ),
            width="100%",
            max_width="76rem",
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
        InventoryState.auth_status == "checking",
        loading_shell("Checking Admin access…"),
        rx.cond(
            InventoryState.auth_status == "admin",
            private_inventory,
            rx.center(
                rx.text("Access denied. Redirecting…"),
                min_height="100vh",
            ),
        ),
    )
