"""add order cancellation fields

Revision ID: 3c1d7a9b4e20
Revises: 8c61d7f04a32
Create Date: 2026-11-27 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "3c1d7a9b4e20"
down_revision: Union[str, Sequence[str], None] = "8c61d7f04a32"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add cancellation metadata without rewriting existing order records."""
    op.add_column(
        "orders",
        sa.Column(
            "is_cancelled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.add_column("orders", sa.Column("cancelled_at", sa.DateTime(), nullable=True))
    op.add_column(
        "orders",
        sa.Column("cancelled_by_username_snapshot", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "orders",
        sa.Column("cancelled_by_role", sa.String(length=16), nullable=True),
    )


def downgrade() -> None:
    """Remove cancellation metadata; this also removes cancellation history."""
    op.drop_column("orders", "cancelled_by_role")
    op.drop_column("orders", "cancelled_by_username_snapshot")
    op.drop_column("orders", "cancelled_at")
    op.drop_column("orders", "is_cancelled")
