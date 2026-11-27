"""add persisted, recipient-scoped notifications

Revision ID: c70f31a2de84
Revises: b49f217a80de
Create Date: 2026-11-27 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c70f31a2de84"
down_revision: Union[str, Sequence[str], None] = "b49f217a80de"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add notification rows without changing existing users, orders, or stock."""
    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("recipient_user_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=80), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=True),
        sa.Column("product_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=False), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=False), nullable=True),
        sa.CheckConstraint(
            "kind IN ('user_order_status', 'admin_new_order', 'admin_low_stock')",
            name="ck_notifications_kind",
        ),
        sa.CheckConstraint(
            "length(trim(title)) BETWEEN 1 AND 80",
            name="ck_notifications_title_length",
        ),
        sa.CheckConstraint(
            "length(trim(message)) BETWEEN 1 AND 500",
            name="ck_notifications_message_length",
        ),
        sa.ForeignKeyConstraint(
            ["order_id"], ["orders.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["product_id"], ["products.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["recipient_user_id"], ["users.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_notifications_recipient_created",
        "notifications",
        ["recipient_user_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_notifications_recipient_read",
        "notifications",
        ["recipient_user_id", "read_at"],
        unique=False,
    )


def downgrade() -> None:
    """Remove only the notifications introduced by this migration."""
    op.drop_index(
        "ix_notifications_recipient_read",
        table_name="notifications",
    )
    op.drop_index(
        "ix_notifications_recipient_created",
        table_name="notifications",
    )
    op.drop_table("notifications")
