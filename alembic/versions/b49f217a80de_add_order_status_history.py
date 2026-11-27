"""add immutable order status history

Revision ID: b49f217a80de
Revises: a17c9e4d5b62
Create Date: 2026-11-27 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b49f217a80de"
down_revision: Union[str, Sequence[str], None] = "a17c9e4d5b62"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create the event table and snapshot existing orders without inventing actors."""
    op.create_table(
        "order_status_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("actor_user_id", sa.Integer(), nullable=True),
        sa.Column("actor_username_snapshot", sa.String(length=64), nullable=False),
        sa.Column("actor_role", sa.String(length=16), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=False), nullable=False),
        sa.CheckConstraint(
            "status IN ('pending', 'processing', 'completed', 'cancelled')",
            name="ck_order_status_events_status",
        ),
        sa.CheckConstraint(
            "actor_role IN ('admin', 'user', 'system')",
            name="ck_order_status_events_actor_role",
        ),
        sa.CheckConstraint(
            "length(trim(actor_username_snapshot)) BETWEEN 1 AND 64",
            name="ck_order_status_events_actor_name_length",
        ),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_order_status_events_order_changed_at",
        "order_status_events",
        ["order_id", "changed_at"],
        unique=False,
    )
    op.execute(
        sa.text(
            """
            INSERT INTO order_status_events (
                order_id,
                status,
                actor_user_id,
                actor_username_snapshot,
                actor_role,
                changed_at
            )
            SELECT
                id,
                CASE WHEN is_cancelled THEN 'cancelled' ELSE status END,
                NULL,
                CASE
                    WHEN is_cancelled
                     AND cancelled_by_username_snapshot IS NOT NULL
                     AND cancelled_by_role IN ('admin', 'user')
                    THEN cancelled_by_username_snapshot
                    ELSE 'Existing order record'
                END,
                CASE
                    WHEN is_cancelled AND cancelled_by_role IN ('admin', 'user')
                    THEN cancelled_by_role
                    ELSE 'system'
                END,
                CASE
                    WHEN is_cancelled AND cancelled_at IS NOT NULL
                    THEN cancelled_at
                    ELSE updated_at
                END
            FROM orders
            """
        )
    )


def downgrade() -> None:
    """Drop the new timeline table without changing order or inventory rows."""
    op.drop_index(
        "ix_order_status_events_order_changed_at",
        table_name="order_status_events",
    )
    op.drop_table("order_status_events")
