"""add_scheduled_start_at_to_races

Revision ID: f4b8c2e19a7d
Revises: e9a3c5d7f1b2
Create Date: 2026-12-13 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f4b8c2e19a7d"
down_revision: str | Sequence[str] | None = "e9a3c5d7f1b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema by adding optional scheduled_start_at column to races."""
    op.add_column("races", sa.Column("scheduled_start_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    """Downgrade schema by removing scheduled_start_at column from races."""
    op.drop_column("races", "scheduled_start_at")
