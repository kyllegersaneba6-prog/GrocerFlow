"""Add append-only records for physically received customer returns.

Revision ID: 9d2f57a0c611
Revises: c70f31a2de84
Create Date: 2026-12-02 00:00:00

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "9d2f57a0c611"
down_revision: Union[str, Sequence[str], None] = "c70f31a2de84"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create receipt tables without changing existing order or stock records."""
    op.create_table(
        "order_return_receipts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("request_id", sa.Integer(), nullable=False),
        sa.Column("received_by_user_id", sa.Integer(), nullable=True),
        sa.Column("received_by_username_snapshot", sa.String(length=64), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=False), nullable=False),
        sa.CheckConstraint(
            "length(trim(received_by_username_snapshot)) BETWEEN 1 AND 64",
            name="ck_order_return_receipts_actor_length",
        ),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["order_return_requests.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["received_by_user_id"],
            ["users.id"],
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_order_return_receipts_request_received",
        "order_return_receipts",
        ["request_id", "received_at"],
    )

    op.create_table(
        "order_return_receipt_items",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("receipt_id", sa.Integer(), nullable=False),
        sa.Column("order_item_id", sa.Integer(), nullable=False),
        sa.Column("sku_snapshot", sa.String(length=32), nullable=False),
        sa.Column("name_snapshot", sa.String(length=120), nullable=False),
        sa.Column("quantity_received", sa.Integer(), nullable=False),
        sa.Column("quantity_restocked", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "quantity_received > 0",
            name="ck_order_return_receipt_items_received_positive",
        ),
        sa.CheckConstraint(
            "quantity_restocked >= 0",
            name="ck_order_return_receipt_items_restocked_nonnegative",
        ),
        sa.CheckConstraint(
            "quantity_restocked <= quantity_received",
            name="ck_order_return_receipt_items_restocked_not_above_received",
        ),
        sa.ForeignKeyConstraint(
            ["receipt_id"],
            ["order_return_receipts.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["order_item_id"],
            ["order_items.id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "receipt_id",
            "order_item_id",
            name="uq_order_return_receipt_items_receipt_order_item",
        ),
    )
    op.create_index(
        "ix_order_return_receipt_items_order_item",
        "order_return_receipt_items",
        ["order_item_id"],
    )


def downgrade() -> None:
    """Remove only the two new return-receipt tables."""
    op.drop_index(
        "ix_order_return_receipt_items_order_item",
        table_name="order_return_receipt_items",
    )
    op.drop_table("order_return_receipt_items")
    op.drop_index(
        "ix_order_return_receipts_request_received",
        table_name="order_return_receipts",
    )
    op.drop_table("order_return_receipts")
