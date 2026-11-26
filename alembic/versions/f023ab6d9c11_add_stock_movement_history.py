"""add stock movement history

Revision ID: f023ab6d9c11
Revises: 7876f3e535f7
Create Date: 2026-11-26 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f023ab6d9c11"
down_revision: Union[str, Sequence[str], None] = "7876f3e535f7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create an additive audit table without rewriting existing inventory."""
    op.create_table(
        "stock_movements",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("sku_snapshot", sa.String(length=32), nullable=False),
        sa.Column("product_name_snapshot", sa.String(length=120), nullable=False),
        sa.Column("quantity_delta", sa.Integer(), nullable=False),
        sa.Column("stock_before", sa.Integer(), nullable=False),
        sa.Column("stock_after", sa.Integer(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("movement_type", sa.String(length=16), nullable=False),
        sa.Column("actor_username_snapshot", sa.String(length=64), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=True),
        sa.Column("actor_user_id", sa.Integer(), nullable=True),
        sa.Column("order_id", sa.Integer(), nullable=True),
        sa.Column("order_number_snapshot", sa.String(length=32), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "movement_type IN ('initial', 'adjustment', 'sale')",
            name="ck_stock_movements_type",
        ),
        sa.CheckConstraint("quantity_delta != 0", name="ck_stock_movements_nonzero"),
        sa.CheckConstraint("stock_before >= 0", name="ck_stock_movements_before_nonnegative"),
        sa.CheckConstraint("stock_after >= 0", name="ck_stock_movements_after_nonnegative"),
        sa.CheckConstraint(
            "stock_after - stock_before = quantity_delta",
            name="ck_stock_movements_delta_matches_stock",
        ),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("stock_movements", schema=None) as batch_op:
        batch_op.create_index("ix_stock_movements_product_id", ["product_id"], unique=False)
        batch_op.create_index("ix_stock_movements_actor_user_id", ["actor_user_id"], unique=False)
        batch_op.create_index("ix_stock_movements_order_id", ["order_id"], unique=False)
        batch_op.create_index("ix_stock_movements_created_at", ["created_at"], unique=False)


def downgrade() -> None:
    """Drop only the audit table added by this revision."""
    with op.batch_alter_table("stock_movements", schema=None) as batch_op:
        batch_op.drop_index("ix_stock_movements_created_at")
        batch_op.drop_index("ix_stock_movements_order_id")
        batch_op.drop_index("ix_stock_movements_actor_user_id")
        batch_op.drop_index("ix_stock_movements_product_id")
    op.drop_table("stock_movements")
