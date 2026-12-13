"""add_race_slugs_and_unique_usernames

Revision ID: e9a3c5d7f1b2
Revises: d4f2b8a1c6e0
Create Date: 2026-12-13 00:00:00.000000

"""

import re
import unicodedata
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e9a3c5d7f1b2"
down_revision: str | Sequence[str] | None = "d4f2b8a1c6e0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_MAX_USERNAME_LENGTH = 64
_MAX_RACE_SLUG_BASE_LENGTH = 80


def _sanitize_username(raw: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", raw).encode("ascii", "ignore").decode("ascii")
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "-", ascii_name).strip("-")
    if len(cleaned) > _MAX_USERNAME_LENGTH:
        cleaned = cleaned[:_MAX_USERNAME_LENGTH].rstrip("-")
    return cleaned or "user"


def _pick_unique_username(base: str, used_lower: set[str]) -> str:
    if base.lower() not in used_lower:
        return base
    suffix_num = 2
    while True:
        suffix = f"-{suffix_num}"
        prefix = base[: _MAX_USERNAME_LENGTH - len(suffix)].rstrip("-") or "user"
        candidate = f"{prefix}{suffix}"
        if candidate.lower() not in used_lower:
            return candidate
        suffix_num += 1


def _slugify_race_name(name: str) -> str:
    ascii_name = (
        unicodedata.normalize("NFKD", name)
        .encode("ascii", "ignore")
        .decode("ascii")
        .lower()
    )
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name).strip("-")
    if len(slug) > _MAX_RACE_SLUG_BASE_LENGTH:
        slug = slug[:_MAX_RACE_SLUG_BASE_LENGTH].rstrip("-")
    return slug or "race"


def _pick_unique_slug(base_slug: str, used_slugs: set[str]) -> str:
    if base_slug not in used_slugs:
        return base_slug
    suffix = 2
    while True:
        candidate = f"{base_slug}-{suffix}"
        if candidate not in used_slugs:
            return candidate
        suffix += 1


def upgrade() -> None:
    """Enforce URL-safe case-insensitive unique usernames and add unique per-user race slugs."""
    bind = op.get_bind()

    user_rows = bind.execute(sa.text("SELECT uid, username FROM users ORDER BY uid")).fetchall()
    used_usernames_lower: set[str] = set()
    for row in user_rows:
        sanitized = _sanitize_username(row.username or "")
        unique_username = _pick_unique_username(sanitized, used_usernames_lower)
        used_usernames_lower.add(unique_username.lower())
        if unique_username != row.username:
            bind.execute(
                sa.text("UPDATE users SET username = :username WHERE uid = :uid"),
                {"username": unique_username, "uid": row.uid},
            )

    op.create_index(
        "ix_users_username_lower",
        "users",
        [sa.text("lower(username)")],
        unique=True,
    )

    op.add_column("races", sa.Column("slug", sa.String(length=255), nullable=True))

    race_rows = bind.execute(sa.text("SELECT uid, user_uid, name FROM races ORDER BY uid")).fetchall()
    used_slugs_by_user: dict[object, set[str]] = {}
    for row in race_rows:
        user_slugs = used_slugs_by_user.setdefault(row.user_uid, set())
        base_slug = _slugify_race_name(row.name or "")
        unique_slug = _pick_unique_slug(base_slug, user_slugs)
        user_slugs.add(unique_slug)
        bind.execute(
            sa.text("UPDATE races SET slug = :slug WHERE uid = :uid"),
            {"slug": unique_slug, "uid": row.uid},
        )

    op.alter_column("races", "slug", existing_type=sa.String(length=255), nullable=False)
    op.create_unique_constraint("uq_races_user_uid_slug", "races", ["user_uid", "slug"])


def downgrade() -> None:
    """Remove race slugs and username uniqueness index."""
    op.drop_constraint("uq_races_user_uid_slug", "races", type_="unique")
    op.drop_column("races", "slug")
    op.drop_index("ix_users_username_lower", table_name="users")
