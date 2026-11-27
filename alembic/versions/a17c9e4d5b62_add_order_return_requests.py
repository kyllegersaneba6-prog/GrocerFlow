"""add order return/refund request records

Revision ID: a17c9e4d5b62
Revises: 3c1d7a9b4e20
Create Date: 2026-11-27 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a17c9e4d5b62"
down_revision: Union[str, Sequence[str], None] = "3c1d7a9b4e20"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add an independent request table without altering saved orders or stock."""
    op.create_table(
        "order_return_requests",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("admin_note", sa.Text(), nullable=True),
        sa.Column(
            "reviewed_by_username_snapshot",
            sa.String(length=64),
            nullable=True,
        ),
        sa.Column("requested_at", sa.DateTime(timezone=False), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=False), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name="ck_order_return_requests_status",
        ),
        sa.CheckConstraint(
            "length(trim(reason)) BETWEEN 10 AND 1000",
            name="ck_order_return_requests_reason_length",
        ),
        sa.CheckConstraint(
            "admin_note IS NULL OR length(admin_note) <= 1000",
            name="ck_order_return_requests_admin_note_length",
        ),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("order_id", name="uq_order_return_requests_order_id"),
    )


def downgrade() -> None:
    """Drop only the new request table."""
    op.drop_table("order_return_requests")
