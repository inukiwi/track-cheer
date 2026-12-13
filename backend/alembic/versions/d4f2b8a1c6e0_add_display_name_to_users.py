"""add_display_name_to_users

Revision ID: d4f2b8a1c6e0
Revises: c8e4a1f92b3d
Create Date: 2026-12-12 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d4f2b8a1c6e0"
down_revision: str | Sequence[str] | None = "c8e4a1f92b3d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema by adding optional display_name column to users."""
    op.add_column("users", sa.Column("display_name", sa.String(length=255), nullable=True))


def downgrade() -> None:
    """Downgrade schema by removing display_name column from users."""
    op.drop_column("users", "display_name")
