"""initial_schema

Revision ID: c8e4a1f92b3d
Revises:
Create Date: 2026-12-01 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c8e4a1f92b3d"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create initial database schema."""
    op.create_table(
        "users",
        sa.Column("uid", sa.UUID(), nullable=False),
        sa.Column("username", sa.String(length=255), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("hashed_password", sa.String(length=255), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.PrimaryKeyConstraint("uid"),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "races",
        sa.Column("uid", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=255), server_default="Untitled Race", nullable=False),
        sa.Column("status", sa.String(length=50), server_default="inactive", nullable=False),
        sa.Column("last_telemetry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "route",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "hr_data",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "gps_data",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("wearable_battery_pct", sa.Integer(), nullable=True),
        sa.Column("phone_battery_pct", sa.Integer(), nullable=True),
        sa.Column("user_uid", sa.UUID(), nullable=True),
        sa.ForeignKeyConstraint(["user_uid"], ["users.uid"]),
        sa.PrimaryKeyConstraint("uid"),
    )
    op.create_index("ix_races_user_uid", "races", ["user_uid"], unique=False)
    op.create_index(
        "ix_races_active_last_telemetry",
        "races",
        ["last_telemetry_at"],
        unique=False,
        postgresql_where=sa.text("status = 'active'"),
    )

    op.create_table(
        "cheer_messages",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("race_uid", sa.UUID(), nullable=False),
        sa.Column("sender_name", sa.String(length=50), nullable=False),
        sa.Column("message_text", sa.String(length=500), nullable=True),
        sa.Column("filename", sa.String(length=255), nullable=True),
        sa.Column(
            "timestamp",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("is_delivered", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["race_uid"], ["races.uid"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_cheer_messages_race_uid", "cheer_messages", ["race_uid"], unique=False)
    op.create_index(
        "ix_cheer_messages_pending",
        "cheer_messages",
        ["race_uid", "timestamp"],
        unique=False,
        postgresql_where=sa.text("is_delivered = false"),
    )

    op.create_table(
        "refresh_tokens",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_uid", sa.UUID(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_uid"], ["users.uid"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_refresh_tokens_user_uid", "refresh_tokens", ["user_uid"], unique=False)
    op.create_index("ix_refresh_tokens_token_hash", "refresh_tokens", ["token_hash"], unique=True)
    op.create_index("ix_refresh_tokens_expires_at", "refresh_tokens", ["expires_at"], unique=False)


def downgrade() -> None:
    """Drop initial database schema."""
    op.drop_index("ix_refresh_tokens_expires_at", table_name="refresh_tokens")
    op.drop_index("ix_refresh_tokens_token_hash", table_name="refresh_tokens")
    op.drop_index("ix_refresh_tokens_user_uid", table_name="refresh_tokens")
    op.drop_table("refresh_tokens")

    op.drop_index("ix_cheer_messages_pending", table_name="cheer_messages")
    op.drop_index("ix_cheer_messages_race_uid", table_name="cheer_messages")
    op.drop_table("cheer_messages")

    op.drop_index("ix_races_active_last_telemetry", table_name="races")
    op.drop_index("ix_races_user_uid", table_name="races")
    op.drop_table("races")

    op.drop_index("ix_users_email", table_name="users")
    op.drop_table("users")
