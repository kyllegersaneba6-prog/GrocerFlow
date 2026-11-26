"""add supplier and receiving records

Revision ID: 8c61d7f04a32
Revises: f023ab6d9c11
Create Date: 2026-11-27 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "8c61d7f04a32"
down_revision: Union[str, Sequence[str], None] = "f023ab6d9c11"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add supplier and receipt tables without altering existing stock rows."""
    op.create_table(
        "suppliers",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("name_key", sa.String(length=120), nullable=False),
        sa.Column("contact_name", sa.String(length=120), nullable=True),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("phone", sa.String(length=40), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("suppliers", schema=None) as batch_op:
        batch_op.create_index("ix_suppliers_name_key", ["name_key"], unique=True)

    op.create_table(
        "stock_receipts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("supplier_id", sa.Integer(), nullable=False),
        sa.Column("receipt_number", sa.String(length=32), nullable=False),
        sa.Column("supplier_name_snapshot", sa.String(length=120), nullable=False),
        sa.Column("reference_number", sa.String(length=100), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("received_by_user_id", sa.Integer(), nullable=True),
        sa.Column("received_by_username_snapshot", sa.String(length=64), nullable=False),
        sa.Column("received_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["supplier_id"], ["suppliers.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["received_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("stock_receipts", schema=None) as batch_op:
        batch_op.create_index("ix_stock_receipts_supplier_id", ["supplier_id"], unique=False)
        batch_op.create_index("ix_stock_receipts_receipt_number", ["receipt_number"], unique=True)
        batch_op.create_index("ix_stock_receipts_received_by_user_id", ["received_by_user_id"], unique=False)
        batch_op.create_index("ix_stock_receipts_received_at", ["received_at"], unique=False)

    op.create_table(
        "stock_receipt_items",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("receipt_id", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=True),
        sa.Column("sku_snapshot", sa.String(length=32), nullable=False),
        sa.Column("product_name_snapshot", sa.String(length=120), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("stock_before", sa.Integer(), nullable=False),
        sa.Column("stock_after", sa.Integer(), nullable=False),
        sa.CheckConstraint("quantity > 0", name="ck_stock_receipt_items_quantity_positive"),
        sa.CheckConstraint("stock_before >= 0", name="ck_stock_receipt_items_before_nonnegative"),
        sa.CheckConstraint("stock_after >= 0", name="ck_stock_receipt_items_after_nonnegative"),
        sa.CheckConstraint(
            "stock_after - stock_before = quantity",
            name="ck_stock_receipt_items_stock_matches_quantity",
        ),
        sa.ForeignKeyConstraint(["receipt_id"], ["stock_receipts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("receipt_id", "product_id", name="uq_stock_receipt_items_product"),
    )
    with op.batch_alter_table("stock_receipt_items", schema=None) as batch_op:
        batch_op.create_index("ix_stock_receipt_items_receipt_id", ["receipt_id"], unique=False)
        batch_op.create_index("ix_stock_receipt_items_product_id", ["product_id"], unique=False)


def downgrade() -> None:
    """Drop only tables introduced by this revision."""
    with op.batch_alter_table("stock_receipt_items", schema=None) as batch_op:
        batch_op.drop_index("ix_stock_receipt_items_product_id")
        batch_op.drop_index("ix_stock_receipt_items_receipt_id")
    op.drop_table("stock_receipt_items")

    with op.batch_alter_table("stock_receipts", schema=None) as batch_op:
        batch_op.drop_index("ix_stock_receipts_received_at")
        batch_op.drop_index("ix_stock_receipts_received_by_user_id")
        batch_op.drop_index("ix_stock_receipts_receipt_number")
        batch_op.drop_index("ix_stock_receipts_supplier_id")
    op.drop_table("stock_receipts")

    with op.batch_alter_table("suppliers", schema=None) as batch_op:
        batch_op.drop_index("ix_suppliers_name_key")
    op.drop_table("suppliers")
