"""PostGIS + users with roles (phase 0)

Revision ID: 0001
Revises:
Create Date: 2026-11-18
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _check(column: str, values: list[str]) -> sa.CheckConstraint:
    allowed = ", ".join(f"'{v}'" for v in values)
    return sa.CheckConstraint(f"{column} IN ({allowed})", name=column)


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("email", sa.String(320), unique=True),
        sa.Column("password_hash", sa.String(255)),
        sa.Column("role", sa.String(16), nullable=False, server_default="tourist"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("language", sa.String(16), nullable=False, server_default="en"),
        sa.Column("currency", sa.String(16), nullable=False, server_default="KZT"),
        sa.Column("country", sa.String(2)),
        sa.Column("default_navigator", sa.String(16), nullable=False, server_default="apple"),
        sa.Column("geo_consent", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("apns_token", sa.String(255)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        _check("role", ["tourist", "moderator", "sponsor", "admin"]),
        _check("language", ["en", "ru"]),
        _check("currency", ["KZT", "USD", "EUR", "RUB"]),
        _check("default_navigator", ["apple", "dgis", "google"]),
    )


def downgrade() -> None:
    op.drop_table("users")
