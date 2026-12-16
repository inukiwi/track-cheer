"""add_subscriptions_and_notifications

Revision ID: c2a9f7e31b4d
Revises: b8d4e2a6f1c3
Create Date: 2026-12-15 21:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c2a9f7e31b4d"
down_revision: str | Sequence[str] | None = "b8d4e2a6f1c3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add user notification preferences, race notification markers, and subscription tables."""
    op.add_column(
        "users",
        sa.Column(
            "notify_email",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
    )
    op.add_column(
        "users",
        sa.Column(
            "notify_web_push",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "users",
        sa.Column(
            "notify_race_starting_soon",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
    )
    op.add_column(
        "users",
        sa.Column(
            "notify_race_started",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
    )

    op.add_column(
        "races",
        sa.Column("starting_soon_notified_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "races",
        sa.Column("started_notified_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_races_starting_soon_pending",
        "races",
        ["scheduled_start_at"],
        postgresql_where=sa.text(
            "status = 'inactive' AND scheduled_start_at IS NOT NULL "
            "AND starting_soon_notified_at IS NULL"
        ),
    )

    op.create_table(
        "user_subscriptions",
        sa.Column("uid", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subscriber_uid", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subscribed_user_uid", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "subscriber_uid <> subscribed_user_uid",
            name="ck_user_subscriptions_no_self",
        ),
        sa.ForeignKeyConstraint(["subscriber_uid"], ["users.uid"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["subscribed_user_uid"], ["users.uid"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("uid"),
        sa.UniqueConstraint(
            "subscriber_uid",
            "subscribed_user_uid",
            name="uq_user_subscriptions_pair",
        ),
    )
    op.create_index(
        "ix_user_subscriptions_subscribed_user_uid",
        "user_subscriptions",
        ["subscribed_user_uid"],
    )
    op.create_index(
        "ix_user_subscriptions_subscriber_created",
        "user_subscriptions",
        ["subscriber_uid", "created_at"],
    )

    op.create_table(
        "push_subscriptions",
        sa.Column("uid", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_uid", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("endpoint", sa.Text(), nullable=False),
        sa.Column("p256dh", sa.String(length=255), nullable=False),
        sa.Column("auth", sa.String(length=255), nullable=False),
        sa.Column("user_agent", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_uid"], ["users.uid"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("uid"),
        sa.UniqueConstraint("endpoint"),
    )
    op.create_index("ix_push_subscriptions_user_uid", "push_subscriptions", ["user_uid"])


def downgrade() -> None:
    """Revert subscription tables, race notification markers, and user preferences."""
    op.drop_index("ix_push_subscriptions_user_uid", table_name="push_subscriptions")
    op.drop_table("push_subscriptions")

    op.drop_index("ix_user_subscriptions_subscriber_created", table_name="user_subscriptions")
    op.drop_index("ix_user_subscriptions_subscribed_user_uid", table_name="user_subscriptions")
    op.drop_table("user_subscriptions")

    op.drop_index("ix_races_starting_soon_pending", table_name="races")
    op.drop_column("races", "started_notified_at")
    op.drop_column("races", "starting_soon_notified_at")

    op.drop_column("users", "notify_race_started")
    op.drop_column("users", "notify_race_starting_soon")
    op.drop_column("users", "notify_web_push")
    op.drop_column("users", "notify_email")
