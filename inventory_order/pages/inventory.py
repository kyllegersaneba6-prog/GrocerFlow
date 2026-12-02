"""Responsive Admin inventory management page."""

from __future__ import annotations

from typing import Any

import reflex as rx

from inventory_order.components.layout import app_header, app_toast_provider, loading_shell
from inventory_order.services.catalog import MAX_STORED_INTEGER
from inventory_order.services.stock_history import STOCK_CHANGE_REASON_OPTIONS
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
            rx.vstack(
                rx.vstack(
                    rx.heading(
                        product.name,
                        size="4",
                        width="100%",
                        text_align="center",
                    ),
                    rx.text(
                        "SKU: ",
                        product.sku,
                        size="2",
                        color="gray",
                        width="100%",
                        text_align="center",
                    ),
                    align="center",
                    spacing="1",
                    width="100%",
                ),
                rx.hstack(
                    _stock_badge(product),
                    rx.cond(
                        product.is_active,
                        rx.badge("Active", color_scheme="green", variant="soft"),
                        rx.badge("Archived", color_scheme="gray", variant="soft"),
                    ),
                    justify="center",
                    width="100%",
                    wrap="wrap",
                ),
                width="100%",
                spacing="2",
            ),
            rx.cond(
                product.description != "",
                rx.text(
                    product.description,
                    color="gray",
                    width="100%",
                    text_align="center",
                ),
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
                        class_name="app-dialog-content",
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
    return rx.vstack(
        rx.vstack(
            rx.heading(
                product.name,
                size="3",
                width="100%",
                text_align="center",
            ),
            rx.text(
                "SKU: ",
                product.sku,
                size="2",
                color="gray",
                width="100%",
                text_align="center",
            ),
            rx.hstack(_stock_badge(product), justify="center", width="100%"),
            rx.text(
                "On hand: ",
                product.stock,
                " · Suggested target: ",
                product.restock_target_quantity,
                " units",
                size="2",
                width="100%",
                text_align="center",
            ),
            align="center",
            spacing="2",
            width="100%",
        ),
        rx.hstack(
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
            wrap="wrap",
        ),
        width="100%",
        spacing="3",
    )


def _restock_alerts() -> rx.Component:
    return rx.cond(
        InventoryState.live_restock_alerts.length() > 0,
        rx.card(
            rx.vstack(
                rx.vstack(
                    rx.vstack(
                        rx.heading(
                            "Restock alerts",
                            size="4",
                            width="100%",
                            text_align="center",
                        ),
                        rx.text(
                            "Active products at or below their low-stock threshold.",
                            size="2",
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
                        rx.badge(
                            InventoryState.live_restock_alerts.length(),
                            " to review",
                            color_scheme="orange",
                        ),
                        width="100%",
                    ),
                    width="100%",
                    spacing="2",
                ),
                rx.text(
                    "Suggested amount brings stock to twice the low-stock threshold, "
                    "capped one unit below the overstock threshold.",
                    size="1",
                    color="gray",
                    width="100%",
                    text_align="center",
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


def _category_field() -> rx.Component:
    return rx.vstack(
        rx.el.label(
            "Category",
            html_for="product-category",
            class_name="form-label",
        ),
        rx.select.root(
            rx.select.trigger(
                id="product-category",
                placeholder="Choose a category",
                aria_label="Category",
                width="100%",
            ),
            rx.select.content(
                rx.foreach(
                    InventoryState.category_options,
                    lambda category: rx.select.item(category, value=category),
                )
            ),
            value=InventoryState.form_category,
            on_change=InventoryState.set_form_category,
            width="100%",
        ),
        width="100%",
        align="start",
        spacing="1",
    )


def _stock_reason_field(
    *,
    select_id: str,
    value: Any,
    on_change: Any,
    helper_text: str,
) -> rx.Component:
    return rx.vstack(
        rx.el.label(
            "Reason for stock change",
            html_for=select_id,
            class_name="form-label",
        ),
        rx.select.root(
            rx.select.trigger(
                id=select_id,
                placeholder="Choose a reason",
                aria_label="Reason for stock change",
                width="100%",
            ),
            rx.select.content(
                *(
                    rx.select.item(reason, value=reason)
                    for reason in STOCK_CHANGE_REASON_OPTIONS
                )
            ),
            value=value,
            on_change=on_change,
            width="100%",
        ),
        rx.text(helper_text, size="1", color="gray"),
        width="100%",
        align="start",
        spacing="1",
    )


def _product_form() -> rx.Component:
    return rx.card(
        rx.vstack(
            rx.vstack(
                rx.dialog.title(
                    rx.cond(
                        InventoryState.editing_product_id == None,
                        "Add product",
                        "Edit product",
                    ),
                    style={
                        "font_size": "var(--font-size-5)",
                        "font_weight": "700",
                        "text_align": "center",
                        "width": "100%",
                    },
                ),
                rx.hstack(
                    rx.spacer(),
                    rx.button(
                        "Close",
                        on_click=InventoryState.close_product_form,
                        variant="ghost",
                        disabled=InventoryState.is_saving,
                    ),
                    width="100%",
                ),
                width="100%",
                spacing="2",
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
                _category_field(),
                columns={"initial": "1"},
                spacing="4",
                width="100%",
            ),
            _stock_reason_field(
                select_id="product-stock-reason",
                value=InventoryState.form_stock_reason,
                on_change=InventoryState.set_form_stock_reason,
                helper_text="Required when the stock quantity changes.",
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
            rx.heading(
                "Change stock",
                size="5",
                width="100%",
                text_align="center",
            ),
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
            _stock_reason_field(
                select_id="stock-change-reason",
                value=InventoryState.stock_reason,
                on_change=InventoryState.set_stock_reason,
                helper_text="Required if the new quantity differs from the current stock.",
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
        class_name="inventory-grid-card",
    )


def inventory_page() -> rx.Component:
    private_inventory = rx.vstack(
        app_toast_provider(),
        app_header(role="admin", active="inventory", logout_handler=InventoryState.logout),
        rx.vstack(
            rx.hstack(
                rx.vstack(
                    rx.heading(
                        "Inventory",
                        size="7",
                        width="100%",
                        text_align="center",
                    ),
                    rx.text(
                        "Manage products, PHP prices, stock, and archive status.",
                        color="gray",
                        width="100%",
                        text_align="center",
                    ),
                    align="center",
                    spacing="1",
                    width="100%",
                ),
                width="100%",
                wrap="wrap",
                align="center",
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
                    rx.select.trigger(placeholder="Category", width="100%"),
                    rx.select.content(
                        rx.select.item("All categories", value="all"),
                        rx.foreach(
                            InventoryState.category_options,
                            lambda category: rx.select.item(
                                category,
                                value=category,
                            ),
                        ),
                    ),
                    value=rx.cond(
                        InventoryState.category_filter == "",
                        "all",
                        InventoryState.category_filter,
                    ),
                    on_change=InventoryState.set_category_filter,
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
                columns={"initial": "1", "sm": "2", "lg": "4"},
                spacing="3",
                width="100%",
            ),
            rx.dialog.root(
                rx.dialog.content(
                    rx.dialog.description(
                        "Enter the product details and starting stock."
                    ),
                    _product_form(),
                    max_width="48rem",
                    width="calc(100vw - 2rem)",
                    max_height="90vh",
                    overflow_y="auto",
                    class_name="app-dialog-content",
                ),
                open=InventoryState.product_form_open,
                on_open_change=InventoryState.set_product_form_open,
            ),
            rx.cond(InventoryState.stock_editor_open, _stock_editor(), rx.fragment()),
            rx.hstack(
                rx.text(
                    InventoryState.live_filtered_products.length(),
                    " matching products",
                    color="gray",
                ),
                rx.spacer(),
                rx.cond(
                    (InventoryState.search_query != "")
                    | (InventoryState.category_filter != "")
                    | (InventoryState.status_filter != "all")
                    | (InventoryState.activity_filter != "active"),
                    rx.button(
                        "Clear filters",
                        on_click=InventoryState.clear_inventory_filters,
                        variant="soft",
                        size="2",
                    ),
                    rx.fragment(),
                ),
                width="100%",
                align="center",
            ),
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
                    class_name="app-loading-state",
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
                            align="center",
                            spacing="3",
                        ),
                        width="100%",
                        min_height="18rem",
                        padding="2rem 1rem",
                        class_name="app-empty-state",
                    ),
                    rx.grid(
                        rx.foreach(InventoryState.live_filtered_products, _product_card),
                        columns={"initial": "1", "sm": "2", "lg": "4"},
                        spacing="4",
                        width="100%",
                    ),
                ),
            ),
            width="100%",
            max_width="96rem",
            margin_x="auto",
            padding={"initial": "1rem", "md": "2rem"},
            spacing="5",
            align="start",
        ),
        rx.button(
            rx.icon("plus", size=24),
            on_click=InventoryState.begin_create,
            disabled=InventoryState.is_saving | InventoryState.is_loading,
            aria_label="Add product",
            title="Add product",
            width="3.5rem",
            height="3.5rem",
            min_width="3.5rem",
            padding="0",
            border_radius="50%",
            class_name="inventory-add-button",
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
