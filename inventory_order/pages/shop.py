"""Responsive User product catalog and isolated cart page."""

from __future__ import annotations

import reflex as rx

from inventory_order.components.layout import (
    app_header,
    app_toast_provider,
    loading_shell,
    user_nav_button,
)
from inventory_order.state.auth import AuthState
from inventory_order.state.shop import CartItemView, CatalogProduct, ShopState


def _catalog_card(product: CatalogProduct) -> rx.Component:
    return rx.card(
        rx.vstack(
            rx.hstack(
                rx.vstack(
                    rx.heading(product.name, size="4", class_name="catalog-product-name"),
                    rx.text(
                        "SKU: ",
                        product.sku,
                        size="2",
                        color="gray",
                        class_name="catalog-product-sku",
                    ),
                    align="start",
                    spacing="1",
                ),
                rx.spacer(),
                rx.badge(
                    product.stock,
                    " available",
                    color_scheme="green",
                    variant="soft",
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
                    rx.cond(product.category == "", "General", product.category),
                    color="gray",
                ),
                rx.spacer(),
                rx.heading(product.price_display, size="5"),
                width="100%",
                wrap="wrap",
                align="center",
            ),
            rx.button(
                rx.hstack(
                    rx.cond(
                        ShopState.pending_add_product_id == product.product_id,
                        rx.spinner(size="1"),
                        rx.fragment(),
                    ),
                    rx.text(
                        rx.cond(
                            ShopState.pending_add_product_id == product.product_id,
                            "Adding…",
                            "Add to cart",
                        )
                    ),
                    align="center",
                    justify="center",
                    spacing="2",
                ),
                on_click=[
                    ShopState.begin_add_to_cart(product.product_id),
                    ShopState.add_to_cart(product.product_id),
                ],
                disabled=(
                    ShopState.cart_busy
                    | ShopState.checkout_busy
                    | ShopState.is_loading
                    | (ShopState.pending_add_product_id != None)
                ),
                width="100%",
            ),
            width="100%",
            align="start",
            spacing="3",
        ),
        width="100%",
        class_name="catalog-card",
    )


def _quantity_editor(item: CartItemView) -> rx.Component:
    return rx.cond(
        ShopState.selected_quantity_product_id == item.product_id,
        rx.hstack(
            rx.input(
                aria_label=f"Quantity for {item.name}",
                type="number",
                min="1",
                max=item.available_stock,
                step="1",
                value=ShopState.quantity_draft,
                on_change=ShopState.set_quantity_draft,
                width="6rem",
            ),
            rx.button(
                "Save",
                on_click=ShopState.save_quantity_edit,
                disabled=ShopState.cart_busy | ShopState.checkout_busy,
                size="1",
            ),
            rx.button(
                "Cancel",
                on_click=ShopState.cancel_quantity_edit,
                variant="soft",
                size="1",
                disabled=ShopState.cart_busy | ShopState.checkout_busy,
            ),
            wrap="wrap",
            align="center",
            spacing="2",
        ),
        rx.hstack(
            rx.button(
                "−",
                aria_label=f"Decrease {item.name} quantity",
                on_click=ShopState.decrease_quantity(item.product_id),
                disabled=ShopState.cart_busy | ShopState.checkout_busy | (item.quantity <= 1),
                variant="soft",
                size="1",
            ),
            rx.text(item.quantity, " in cart", min_width="5rem", align="center"),
            rx.button(
                "+",
                aria_label=f"Increase {item.name} quantity",
                on_click=ShopState.increase_quantity(item.product_id),
                disabled=ShopState.cart_busy | ShopState.checkout_busy | (item.quantity >= item.available_stock),
                variant="soft",
                size="1",
            ),
            rx.button(
                "Edit",
                on_click=ShopState.begin_quantity_edit(item.product_id),
                variant="ghost",
                size="1",
                disabled=ShopState.cart_busy | ShopState.checkout_busy,
            ),
            wrap="wrap",
            align="center",
            spacing="2",
        ),
    )


def _cart_row(item: CartItemView) -> rx.Component:
    return rx.card(
        rx.vstack(
            rx.hstack(
                rx.vstack(
                    rx.heading(item.name, size="3"),
                    rx.text("SKU: ", item.sku, size="1", color="gray"),
                    align="start",
                    spacing="1",
                ),
                rx.spacer(),
                rx.button(
                    "Remove",
                    on_click=ShopState.remove_from_cart(item.product_id),
                    disabled=ShopState.cart_busy | ShopState.checkout_busy,
                    color_scheme="red",
                    variant="ghost",
                    size="1",
                ),
                width="100%",
                align="start",
            ),
            rx.hstack(
                rx.text(item.price_display, " each", color="gray"),
                rx.spacer(),
                _quantity_editor(item),
                width="100%",
                wrap="wrap",
                align="center",
            ),
            rx.hstack(
                rx.text("Line subtotal", color="gray"),
                rx.spacer(),
                rx.text(item.line_total_display, weight="bold"),
                width="100%",
            ),
            rx.cond(
                ShopState.selected_quantity_product_id == item.product_id,
                rx.cond(
                    ShopState.quantity_error != "",
                    rx.text(ShopState.quantity_error, color="red", role="alert"),
                    rx.fragment(),
                ),
                rx.fragment(),
            ),
            width="100%",
            align="start",
            spacing="3",
        ),
        width="100%",
        class_name="cart-row",
    )


def _cart_panel() -> rx.Component:
    return rx.card(
        rx.vstack(
            rx.hstack(
                rx.vstack(
                    rx.text("This cart is private to your signed-in session.", size="2", color="gray"),
                    align="start",
                    spacing="1",
                ),
                rx.spacer(),
                rx.cond(
                    ShopState.cart_items != [],
                    rx.alert_dialog.root(
                        rx.alert_dialog.trigger(
                            rx.button(
                                "Clear cart",
                                disabled=ShopState.cart_busy | ShopState.checkout_busy,
                                variant="soft",
                                color_scheme="red",
                                size="1",
                            )
                        ),
                        rx.alert_dialog.content(
                            rx.alert_dialog.title("Clear your cart?"),
                            rx.alert_dialog.description(
                                "This removes all items from your current cart. No order will be created."
                            ),
                            rx.hstack(
                                rx.alert_dialog.cancel(rx.button("Keep cart", variant="soft")),
                                rx.alert_dialog.action(
                                    rx.button(
                                        "Clear cart",
                                        on_click=ShopState.clear_cart,
                                        color_scheme="red",
                                        disabled=ShopState.cart_busy | ShopState.checkout_busy,
                                    )
                                ),
                                justify="end",
                                spacing="3",
                            ),
                            max_width="28rem",
                            class_name="app-dialog-content",
                        ),
                    ),
                    rx.fragment(),
                ),
                width="100%",
                align="start",
                wrap="wrap",
            ),
            rx.cond(
                ShopState.cart_items == [],
                rx.center(
                    rx.vstack(
                        rx.text("No items yet.", weight="medium"),
                        rx.text("Add an available product to get started.", color="gray", size="2"),
                        align="center",
                        spacing="2",
                    ),
                    min_height="11rem",
                    width="100%",
                    class_name="app-empty-state",
                ),
                rx.vstack(
                    rx.foreach(ShopState.cart_items, _cart_row),
                    width="100%",
                    align="stretch",
                    spacing="3",
                ),
            ),
            rx.separator(),
            rx.hstack(
                rx.text("Subtotal"),
                rx.spacer(),
                rx.text(ShopState.cart_subtotal_display, weight="bold"),
                width="100%",
            ),
            rx.hstack(
                rx.text("Total", size="4", weight="bold"),
                rx.spacer(),
                rx.heading(ShopState.cart_total_display, size="5"),
                width="100%",
            ),
            rx.text("Checkout creates an order and updates stock. No payment is processed.", color="gray", size="1"),
            rx.cond(
                ShopState.cart_items != [],
                rx.button(
                    rx.hstack(
                        rx.cond(
                            ShopState.checkout_review_pending,
                            rx.spinner(size="1"),
                            rx.fragment(),
                        ),
                        rx.text(
                            rx.cond(
                                ShopState.checkout_review_pending,
                                "Checking…",
                                "Review checkout",
                            )
                        ),
                        align="center",
                        justify="center",
                        spacing="2",
                    ),
                    on_click=[
                        ShopState.begin_checkout_review,
                        ShopState.start_checkout,
                    ],
                    disabled=(
                        ShopState.cart_busy
                        | ShopState.checkout_busy
                        | ShopState.checkout_review_pending
                    ),
                    width="100%",
                ),
                rx.fragment(),
            ),
            rx.cond(
                ShopState.checkout_confirmation_open,
                rx.card(
                    rx.vstack(
                        rx.heading("Confirm your order", size="4"),
                        rx.text("The current database prices and stock were checked."),
                        rx.cond(
                            ShopState.checkout_price_warning != "",
                            rx.text(
                                ShopState.checkout_price_warning,
                                color="orange",
                                role="alert",
                            ),
                            rx.fragment(),
                        ),
                        rx.cond(
                            ShopState.checkout_inventory_warning != "",
                            rx.text(
                                ShopState.checkout_inventory_warning,
                                color="orange",
                                role="alert",
                            ),
                            rx.fragment(),
                        ),
                        rx.hstack(
                            rx.text("Total"),
                            rx.spacer(),
                            rx.heading(ShopState.checkout_total_display, size="5"),
                            width="100%",
                        ),
                        rx.text("Confirming will reserve stock and save this order. It will not charge you." , color="gray", size="2"),
                        rx.hstack(
                            rx.button(
                                "Back to cart",
                                on_click=ShopState.cancel_checkout,
                                disabled=ShopState.checkout_busy,
                                variant="soft",
                            ),
                            rx.button(
                                rx.cond(
                                    ShopState.checkout_busy,
                                    "Placing order…",
                                    rx.cond(
                                        ShopState.checkout_price_warning != "",
                                        "Accept updated prices & place order",
                                        "Confirm order",
                                    ),
                                ),
                                on_click=ShopState.confirm_checkout,
                                disabled=ShopState.checkout_busy | ShopState.cart_busy,
                            ),
                            width="100%",
                            wrap="wrap",
                        ),
                        width="100%",
                        align="start",
                        spacing="3",
                    ),
                    width="100%",
                    border_color="orange",
                ),
                rx.fragment(),
            ),
            rx.cond(
                ShopState.last_order_number != "",
                rx.card(
                    rx.vstack(
                        rx.heading("Order placed", size="4"),
                        rx.text("Order number: ", ShopState.last_order_number, weight="bold"),
                        rx.text("Total: ", ShopState.last_order_total_display),
                        rx.text("No payment was processed.", color="gray", size="2"),
                        user_nav_button(
                            "View my orders",
                            "/user/orders",
                            "orders",
                            variant="soft",
                        ),
                        align="start",
                        spacing="2",
                    ),
                    width="100%",
                ),
                rx.fragment(),
            ),
            width="100%",
            align="start",
            spacing="4",
        ),
        width="100%",
    )


def user_cart_dialog() -> rx.Component:
    """Share the cart button and dialog across every User header."""
    return rx.dialog.root(
        rx.dialog.trigger(
            rx.button(
                rx.hstack(
                    rx.icon("shopping-cart", size=18),
                    rx.badge(
                        ShopState.cart_quantity_count,
                        color_scheme="indigo",
                        variant="solid",
                    ),
                    align="center",
                    spacing="2",
                ),
                aria_label="Open shopping cart",
                variant="soft",
                size="2",
            )
        ),
        rx.dialog.content(
            rx.hstack(
                rx.dialog.title("Your cart"),
                rx.spacer(),
                rx.dialog.close(
                    rx.button(
                        rx.icon("arrow-left", size=18),
                        aria_label="Back to shop",
                        title="Back to shop",
                        variant="ghost",
                        size="2",
                    )
                ),
                align="center",
                width="100%",
            ),
            rx.dialog.description("Review your items and checkout."),
            _cart_panel(),
            max_width="48rem",
            width="calc(100vw - 2rem)",
            max_height="85vh",
            overflow_y="auto",
            class_name="cart-dialog-content",
        ),
    )


def shop_page() -> rx.Component:
    private_shop = rx.vstack(
        app_toast_provider(),
        app_header(
            role="user",
            active="shop",
            logout_handler=ShopState.logout,
            trailing_action=user_cart_dialog(),
        ),
        rx.cond(
            AuthState.pending_navigation == "shop",
            rx.center(
                rx.vstack(
                    rx.spinner(size="3"),
                    rx.text("Loading the shop…", color="gray"),
                    align="center",
                    spacing="3",
                ),
                min_height="65vh",
                width="100%",
                class_name="app-loading-state",
            ),
            rx.vstack(
            rx.vstack(
                rx.heading(
                    "Shop catalog",
                    size="7",
                    width="100%",
                    text_align="center",
                    class_name="user-page-title",
                ),
                rx.text(
                    "Browse active products, check availability, and manage your cart.",
                    color="gray",
                    size="3",
                    width="100%",
                    text_align="center",
                ),
                align="center",
                spacing="2",
                width="100%",
            ),
            rx.vstack(
                rx.vstack(
                    rx.hstack(
                        rx.heading("Available products", size="5"),
                        rx.spacer(),
                        rx.button(
                            rx.hstack(
                                rx.cond(
                                    ShopState.is_loading,
                                    rx.spinner(size="1"),
                                    rx.icon("refresh-cw", size=15),
                                ),
                                rx.text(
                                    rx.cond(
                                        ShopState.is_loading,
                                        "Refreshing…",
                                        "Refresh",
                                    )
                                ),
                                align="center",
                                spacing="2",
                            ),
                            on_click=[
                                ShopState.begin_shop_refresh,
                                ShopState.refresh_shop,
                            ],
                            disabled=ShopState.is_loading | ShopState.cart_busy | ShopState.checkout_busy,
                            variant="soft",
                            size="2",
                        ),
                        width="100%",
                        wrap="wrap",
                        align="center",
                    ),
                    rx.input(
                        aria_label="Search products",
                        placeholder="Search products, SKU, or category",
                        value=ShopState.catalog_search,
                        on_change=ShopState.set_catalog_search,
                        width="100%",
                    ),
                    rx.cond(
                        ShopState.is_loading,
                        rx.center(
                            rx.vstack(
                                rx.spinner(size="3"),
                                rx.text("Loading available products…", color="gray"),
                                align="center",
                                spacing="3",
                            ),
                            min_height="26rem",
                            width="100%",
                            class_name="app-loading-state",
                        ),
                        rx.cond(
                            ShopState.filtered_catalog == [],
                            rx.center(
                                rx.vstack(
                                    rx.heading(
                                        rx.cond(
                                            ShopState.catalog_products == [],
                                            "No products available",
                                            "No matching products",
                                        ),
                                        size="4",
                                    ),
                                    rx.text(
                                        rx.cond(
                                            ShopState.catalog_products == [],
                                            "Please check back later for available inventory.",
                                            "Try a different product name, SKU, or category.",
                                        ),
                                        color="gray",
                                    ),
                                    align="center",
                                    spacing="2",
                                ),
                                min_height="18rem",
                                width="100%",
                                class_name="app-empty-state",
                            ),
                            rx.grid(
                                rx.foreach(ShopState.filtered_catalog, _catalog_card),
                                columns={"initial": "1", "md": "2", "lg": "3"},
                                spacing="4",
                                width="100%",
                            ),
                        ),
                    ),
                    width="100%",
                    align="stretch",
                    spacing="4",
                ),
                width="100%",
            ),
            width="100%",
            max_width="84rem",
            margin_x="auto",
            padding={"initial": "1rem", "md": "2rem"},
            spacing="5",
            align="start",
        ),
        ),
        width="100%",
        min_height="100vh",
        align="start",
        spacing="0",
        class_name="app-page",
    )
    return rx.cond(
        AuthState.auth_status == "checking",
        loading_shell("Checking your account…"),
        rx.cond(
            AuthState.auth_status == "user",
            rx.cond(
                ShopState.cart_owner_username == AuthState.username,
                private_shop,
                loading_shell("Loading your private cart…"),
            ),
            rx.center(rx.text("Access denied. Redirecting…"), min_height="100vh"),
        ),
    )
