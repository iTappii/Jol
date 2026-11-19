"""Trips, day plans and sign-in (phase 2)

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-18
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SEGMENTS = ["economy", "mid", "premium"]
MODES = ["walk", "transit", "taxi", "car", "transfer"]


def _in(_table: str, column: str, values: list[str], nullable: bool = False) -> sa.CheckConstraint:
    allowed = ", ".join(f"'{v}'" for v in values)
    expr = f"{column} IN ({allowed})"
    if nullable:
        expr = f"{column} IS NULL OR {expr}"
    # the metadata naming convention prefixes "ck_<table>_" to this name
    return sa.CheckConstraint(expr, name=f"{column}")


def _ts(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "trips",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE")),
        sa.Column("claim_token_hash", sa.String(64)),
        sa.Column("saved_at", sa.DateTime(timezone=True)),
        sa.Column("start_date", sa.Date()),
        sa.Column("days", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(16), nullable=False, server_default="KZT"),
        sa.Column("budget_amount", sa.Integer()),
        sa.Column("budget_scope", sa.String(16), nullable=False, server_default="trip"),
        sa.Column("budget_includes_lodging", sa.Boolean(), nullable=False,
                  server_default=sa.true()),
        sa.Column("budget_total_kzt", sa.Integer()),
        sa.Column("daily_budget_kzt", sa.Integer()),
        sa.Column("segment", sa.String(16), nullable=False, server_default="mid"),
        sa.Column("lodging_mode", sa.String(16), nullable=False, server_default="ignore"),
        sa.Column("styles", ARRAY(sa.String(24)), nullable=False, server_default="{}"),
        sa.Column("pace", sa.String(16), nullable=False, server_default="calm"),
        sa.Column("transport", sa.String(16), nullable=False, server_default="walk_transit"),
        sa.Column("quiet_mode", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_top_route", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("language", sa.String(16), nullable=False, server_default="en"),
        sa.Column("warnings", JSONB(), nullable=False, server_default="[]"),
        sa.Column("generation_ms", sa.Integer()),
        sa.Column("generator_version", sa.String(16), nullable=False, server_default="1"),
        _ts("created_at"),
        _ts("updated_at"),
        sa.CheckConstraint("days BETWEEN 1 AND 30", name="days"),
        _in("trips", "currency", ["KZT", "USD", "EUR", "RUB"]),
        _in("trips", "budget_scope", ["trip", "day"]),
        _in("trips", "segment", SEGMENTS),
        _in("trips", "lodging_mode", ["booked", "suggest", "ignore"]),
        _in("trips", "pace", ["calm", "active"]),
        _in("trips", "transport", ["walk_transit", "taxi", "own_car"]),
        _in("trips", "language", ["en", "ru"]),
    )
    op.create_index("ix_trips_user_id", "trips", ["user_id"])
    op.create_index("ix_trips_created_at", "trips", ["created_at"])

    op.create_table(
        "trip_wishes",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("trip_id", sa.Uuid(), sa.ForeignKey("trips.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("place_id", sa.BigInteger(), sa.ForeignKey("places.id", ondelete="CASCADE")),
        sa.Column("dish_id", sa.BigInteger(), sa.ForeignKey("dishes.id", ondelete="CASCADE")),
        sa.Column("status", sa.String(16), nullable=False, server_default="planned"),
        sa.Column("unplaced_reason", sa.String(24)),
        _in("trip_wishes", "kind", ["place", "dish"]),
        _in("trip_wishes", "status", ["planned", "unplaced"]),
        sa.CheckConstraint(
            "(place_id IS NOT NULL AND dish_id IS NULL)"
            " OR (place_id IS NULL AND dish_id IS NOT NULL)",
            name="one_target",
        ),
    )
    op.create_index("ix_trip_wishes_trip_id", "trip_wishes", ["trip_id"])

    op.create_table(
        "stays",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("trip_id", sa.Uuid(), sa.ForeignKey("trips.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("place_id", sa.BigInteger(), sa.ForeignKey("places.id", ondelete="SET NULL")),
        sa.Column("address", sa.String(255)),
        sa.Column("lat", sa.Float()),
        sa.Column("lon", sa.Float()),
        sa.Column("geocoded", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("first_night", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_night", sa.Integer()),
        sa.Column("price_per_night_kzt", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(16), nullable=False, server_default="own"),
        _in("stays", "source", ["own", "suggested"]),
    )
    op.create_index("ix_stays_trip_id", "stays", ["trip_id"])

    op.create_table(
        "day_plans",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("trip_id", sa.Uuid(), sa.ForeignKey("trips.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("day_index", sa.Integer(), nullable=False),
        sa.Column("date", sa.Date()),
        sa.Column("stay_id", sa.BigInteger(), sa.ForeignKey("stays.id", ondelete="SET NULL")),
        sa.Column("segment", sa.String(16), nullable=False),
        sa.Column("theme", sa.String(24), nullable=False, server_default="mixed"),
        sa.Column("is_excursion", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("overnight", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("weather", JSONB(), nullable=False, server_default="{}"),
        sa.Column("base_lat", sa.Float(), nullable=False),
        sa.Column("base_lon", sa.Float(), nullable=False),
        sa.Column("entry_kzt", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("food_kzt", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("transport_kzt", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("lodging_kzt", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("depart_mode", sa.String(16)),
        sa.Column("depart_minutes", sa.Integer()),
        sa.Column("depart_distance_m", sa.Integer()),
        sa.Column("depart_cost_kzt", sa.Integer()),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        _ts("created_at"),
        _ts("updated_at"),
        sa.UniqueConstraint("trip_id", "day_index", name="uq_day_plans_day"),
        _in("day_plans", "segment", SEGMENTS),
        _in("day_plans", "depart_mode", MODES, nullable=True),
    )
    op.create_index("ix_day_plans_trip_id", "day_plans", ["trip_id"])

    op.create_table(
        "plan_items",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("day_plan_id", sa.BigInteger(), sa.ForeignKey("day_plans.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("place_id", sa.BigInteger(), sa.ForeignKey("places.id", ondelete="RESTRICT"),
                  nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("meal", sa.String(8)),
        sa.Column("start_minute", sa.Integer(), nullable=False),
        sa.Column("duration_min", sa.Integer(), nullable=False),
        sa.Column("is_mandatory", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("cost_kzt", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(16), nullable=False, server_default="planned"),
        sa.Column("reason_code", sa.String(24), nullable=False, server_default="popular"),
        sa.Column("reason_params", JSONB(), nullable=False, server_default="{}"),
        sa.Column("alternatives", JSONB(), nullable=False, server_default="[]"),
        sa.Column("next_mode", sa.String(16)),
        sa.Column("next_minutes", sa.Integer()),
        sa.Column("next_distance_m", sa.Integer()),
        sa.Column("next_cost_kzt", sa.Integer()),
        sa.UniqueConstraint("day_plan_id", "position", name="uq_plan_items_position"),
        _in("plan_items", "kind", ["sight", "meal"]),
        _in("plan_items", "status", ["planned", "visited", "skipped"]),
        _in("plan_items", "next_mode", MODES, nullable=True),
    )
    op.create_index("ix_plan_items_day_plan_id", "plan_items", ["day_plan_id"])
    op.create_index("ix_plan_items_place_id", "plan_items", ["place_id"])

    op.create_table(
        "auth_identities",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("provider", sa.String(16), nullable=False),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("email", sa.String(320)),
        _ts("created_at"),
        sa.UniqueConstraint("provider", "subject", name="uq_auth_identities_subject"),
        _in("auth_identities", "provider", ["apple", "google", "email"]),
    )
    op.create_index("ix_auth_identities_user_id", "auth_identities", ["user_id"])

    op.create_table(
        "refresh_tokens",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        _ts("created_at"),
    )
    op.create_index("ix_refresh_tokens_user_id", "refresh_tokens", ["user_id"])

    op.create_table(
        "email_codes",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        _ts("created_at"),
    )
    op.create_index("ix_email_codes_email", "email_codes", ["email"])


def downgrade() -> None:
    for table in ("email_codes", "refresh_tokens", "auth_identities", "plan_items",
                  "day_plans", "stays", "trip_wishes", "trips"):
        op.drop_table(table)
