"""add nullable google_sub column to users

Revision ID: d3b7f40e8a12
Revises: c7e2a91b4f08
Create Date: 2026-12-23 10:24:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "d3b7f40e8a12"
down_revision: Union[str, Sequence[str], None] = "c7e2a91b4f08"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add nullable unique indexed google_sub column without touching existing rows."""
    op.add_column(
        "users",
        sa.Column("google_sub", sa.String(length=255), nullable=True),
    )
    op.create_index(
        op.f("ix_users_google_sub"),
        "users",
        ["google_sub"],
        unique=True,
    )


def downgrade() -> None:
    """Remove google_sub index and column."""
    op.drop_index(op.f("ix_users_google_sub"), table_name="users")
    op.drop_column("users", "google_sub")
