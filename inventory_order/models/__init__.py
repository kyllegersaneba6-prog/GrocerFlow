"""Database models exported for app and migration discovery."""

from inventory_order.models.base import Base
from inventory_order.models.auth_session import AuthSession
from inventory_order.models.order import Order, OrderItem
from inventory_order.models.order_return_request import OrderReturnRequest
from inventory_order.models.order_return_receipt import (
    OrderReturnReceipt,
    OrderReturnReceiptItem,
)
from inventory_order.models.order_status_event import OrderStatusEvent
from inventory_order.models.notification import Notification
from inventory_order.models.product import Product
from inventory_order.models.stock_receipt import StockReceipt, StockReceiptItem
from inventory_order.models.stock_movement import StockMovement
from inventory_order.models.supplier import Supplier
from inventory_order.models.user import User

__all__ = [
    "AuthSession",
    "Base",
    "Order",
    "OrderItem",
    "OrderReturnRequest",
    "OrderReturnReceipt",
    "OrderReturnReceiptItem",
    "OrderStatusEvent",
    "Notification",
    "Product",
    "StockReceipt",
    "StockReceiptItem",
    "StockMovement",
    "Supplier",
    "User",
]
