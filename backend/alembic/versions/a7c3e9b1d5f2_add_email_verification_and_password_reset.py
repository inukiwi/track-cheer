"""add_email_verification_and_password_reset

Revision ID: a7c3e9b1d5f2
Revises: f4b8c2e19a7d
Create Date: 2026-12-14 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a7c3e9b1d5f2"
down_revision: str | Sequence[str] | None = "f4b8c2e19a7d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add email verification columns on users and create user_action_tokens table."""
    op.add_column(
        "users",
        sa.Column(
            "email_verified",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
    )
    op.alter_column(
        "users",
        "email_verified",
        existing_type=sa.Boolean(),
        server_default=sa.text("false"),
    )
    op.add_column(
        "users",
        sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column("pending_email", sa.String(length=255), nullable=True),
    )

    op.create_table(
        "user_action_tokens",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_uid", sa.UUID(), nullable=False),
        sa.Column("purpose", sa.String(length=32), nullable=False),
        sa.Column("target_email", sa.String(length=255), nullable=True),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_uid"], ["users.uid"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_user_action_tokens_user_uid_purpose",
        "user_action_tokens",
        ["user_uid", "purpose"],
        unique=False,
    )
    op.create_index(
        "ix_user_action_tokens_token_hash",
        "user_action_tokens",
        ["token_hash"],
        unique=True,
    )
    op.create_index(
        "ix_user_action_tokens_expires_at",
        "user_action_tokens",
        ["expires_at"],
        unique=False,
    )


def downgrade() -> None:
    """Remove user_action_tokens table and email verification columns from users."""
    op.drop_index("ix_user_action_tokens_expires_at", table_name="user_action_tokens")
    op.drop_index("ix_user_action_tokens_token_hash", table_name="user_action_tokens")
    op.drop_index("ix_user_action_tokens_user_uid_purpose", table_name="user_action_tokens")
    op.drop_table("user_action_tokens")

    op.drop_column("users", "pending_email")
    op.drop_column("users", "email_verified_at")
    op.drop_column("users", "email_verified")
