"""normalize_telemetry_and_add_batches

Revision ID: b8d4e2a6f1c3
Revises: a7c3e9b1d5f2
Create Date: 2026-12-15 20:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b8d4e2a6f1c3"
down_revision: str | Sequence[str] | None = "a7c3e9b1d5f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Normalize GPS/HR telemetry into dedicated tables and add telemetry_batches."""
    op.create_table(
        "race_gps_points",
        sa.Column("race_uid", sa.UUID(), nullable=False),
        sa.Column("timestamp", sa.BigInteger(), nullable=False),
        sa.Column("latitude", sa.Double(), nullable=False),
        sa.Column("longitude", sa.Double(), nullable=False),
        sa.ForeignKeyConstraint(["race_uid"], ["races.uid"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("race_uid", "timestamp"),
    )

    op.create_table(
        "race_hr_points",
        sa.Column("race_uid", sa.UUID(), nullable=False),
        sa.Column("timestamp", sa.BigInteger(), nullable=False),
        sa.Column("bpm", sa.SmallInteger(), nullable=False),
        sa.ForeignKeyConstraint(["race_uid"], ["races.uid"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("race_uid", "timestamp"),
    )

    op.create_table(
        "telemetry_batches",
        sa.Column("race_uid", sa.UUID(), nullable=False),
        sa.Column("batch_id", sa.UUID(), nullable=False),
        sa.Column("client_session_id", sa.String(length=64), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("gps_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("hr_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["race_uid"], ["races.uid"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("race_uid", "batch_id"),
        sa.UniqueConstraint(
            "race_uid",
            "client_session_id",
            "seq",
            name="uq_telemetry_batches_race_session_seq",
        ),
    )

    op.execute(
        """
        INSERT INTO race_gps_points (race_uid, timestamp, latitude, longitude)
        SELECT
            r.uid,
            (elem->>0)::bigint,
            (elem->>1)::double precision,
            (elem->>2)::double precision
        FROM races r
        CROSS JOIN LATERAL jsonb_array_elements(COALESCE(r.gps_data, '[]'::jsonb)) AS elem
        WHERE jsonb_typeof(r.gps_data) = 'array'
          AND jsonb_typeof(elem) = 'array'
          AND jsonb_array_length(elem) >= 3
        ON CONFLICT (race_uid, timestamp) DO NOTHING
        """
    )

    op.execute(
        """
        INSERT INTO race_hr_points (race_uid, timestamp, bpm)
        SELECT
            r.uid,
            (elem->>0)::bigint,
            (elem->>1)::smallint
        FROM races r
        CROSS JOIN LATERAL jsonb_array_elements(COALESCE(r.hr_data, '[]'::jsonb)) AS elem
        WHERE jsonb_typeof(r.hr_data) = 'array'
          AND jsonb_typeof(elem) = 'array'
          AND jsonb_array_length(elem) >= 2
        ON CONFLICT (race_uid, timestamp) DO NOTHING
        """
    )

    op.drop_column("races", "gps_data")
    op.drop_column("races", "hr_data")


def downgrade() -> None:
    """Restore JSONB telemetry columns on races and drop normalized telemetry tables."""
    op.add_column(
        "races",
        sa.Column(
            "hr_data",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "races",
        sa.Column(
            "gps_data",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )

    op.execute(
        """
        UPDATE races r
        SET gps_data = COALESCE(
            (
                SELECT jsonb_agg(
                    jsonb_build_array(g.timestamp, g.latitude, g.longitude)
                    ORDER BY g.timestamp
                )
                FROM race_gps_points g
                WHERE g.race_uid = r.uid
            ),
            '[]'::jsonb
        )
        """
    )

    op.execute(
        """
        UPDATE races r
        SET hr_data = COALESCE(
            (
                SELECT jsonb_agg(
                    jsonb_build_array(h.timestamp, h.bpm)
                    ORDER BY h.timestamp
                )
                FROM race_hr_points h
                WHERE h.race_uid = r.uid
            ),
            '[]'::jsonb
        )
        """
    )

    op.drop_table("telemetry_batches")
    op.drop_table("race_hr_points")
    op.drop_table("race_gps_points")
