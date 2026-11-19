"""Weather by cell and proposals to change the plan (phase 4)

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-19
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _in(column: str, values: list[str]) -> sa.CheckConstraint:
    allowed = ", ".join(f"'{v}'" for v in values)
    # the metadata naming convention prefixes "ck_<table>_" to this name
    return sa.CheckConstraint(f"{column} IN ({allowed})", name=column)


def upgrade() -> None:
    op.create_table(
        "weather_cells",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("key", sa.String(40), nullable=False, unique=True),
        sa.Column("lat", sa.Float(), nullable=False),
        sa.Column("lon", sa.Float(), nullable=False),
        sa.Column("altitude_m", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
    )
    op.create_table(
        "weather_snapshots",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("cell_id", sa.BigInteger(),
                  sa.ForeignKey("weather_cells.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        _in("kind", ["current", "hourly", "daily"]),
        sa.UniqueConstraint("cell_id", "kind", name="uq_weather_snapshots_cell"),
    )
    op.create_index("ix_weather_snapshots_cell_id", "weather_snapshots", ["cell_id"])

    op.create_table(
        "plan_proposals",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("trip_id", sa.Uuid(), sa.ForeignKey("trips.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="proposed"),
        sa.Column("day_id", sa.BigInteger(),
                  sa.ForeignKey("day_plans.id", ondelete="CASCADE")),
        sa.Column("payload", JSONB(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.Column("notified_at", sa.DateTime(timezone=True)),
        _in("kind", ["swap_days", "indoor_alternative", "remove_excursion"]),
        _in("status", ["proposed", "accepted", "declined", "expired"]),
    )
    op.create_index("ix_plan_proposals_trip_id", "plan_proposals", ["trip_id"])
    op.create_index("ix_plan_proposals_trip_status", "plan_proposals", ["trip_id", "status"])
    op.create_index(
        "ix_plan_proposals_open", "plan_proposals", ["trip_id", "kind", "day_id"],
        postgresql_where=sa.text("status = 'proposed'"),
    )

    op.add_column("day_plans", sa.Column("cell_weather", JSONB(), nullable=False,
                                         server_default="{}"))
    op.add_column("day_plans", sa.Column("weather_score", sa.Float()))
    op.add_column("day_plans", sa.Column("weather_checked_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("day_plans", "weather_checked_at")
    op.drop_column("day_plans", "weather_score")
    op.drop_column("day_plans", "cell_weather")
    op.drop_table("plan_proposals")
    op.drop_table("weather_snapshots")
    op.drop_table("weather_cells")
