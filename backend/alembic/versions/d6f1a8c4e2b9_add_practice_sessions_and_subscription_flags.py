"""add_practice_sessions_and_subscription_flags

Revision ID: d6f1a8c4e2b9
Revises: c2a9f7e31b4d
Create Date: 2026-12-16 18:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d6f1a8c4e2b9"
down_revision: str | Sequence[str] | None = "c2a9f7e31b4d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add practice session columns/index on races and subscription scope flags."""
    op.add_column(
        "races",
        sa.Column(
            "session_type",
            sa.String(length=50),
            nullable=False,
            server_default="race",
        ),
    )
    op.add_column(
        "races",
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_check_constraint(
        "ck_races_session_type",
        "races",
        "session_type IN ('race', 'practice')",
    )
    op.create_index(
        "ix_races_practice_activity",
        "races",
        ["last_telemetry_at", "created_at"],
        unique=False,
        postgresql_where=sa.text("session_type = 'practice'"),
    )

    op.add_column(
        "user_subscriptions",
        sa.Column(
            "subscribe_races",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
    )
    op.add_column(
        "user_subscriptions",
        sa.Column(
            "subscribe_practice",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.create_check_constraint(
        "ck_user_subscriptions_any_enabled",
        "user_subscriptions",
        "subscribe_races OR subscribe_practice",
    )


def downgrade() -> None:
    """Remove practice session columns/index and subscription scope flags."""
    op.drop_constraint(
        "ck_user_subscriptions_any_enabled",
        "user_subscriptions",
        type_="check",
    )
    op.drop_column("user_subscriptions", "subscribe_practice")
    op.drop_column("user_subscriptions", "subscribe_races")

    op.drop_index("ix_races_practice_activity", table_name="races")
    op.drop_constraint("ck_races_session_type", "races", type_="check")
    op.drop_column("races", "created_at")
    op.drop_column("races", "session_type")
