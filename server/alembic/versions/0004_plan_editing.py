"""Editing the plan: transport choices, visited marks, idempotent edit batches (phase 3)

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-19
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MODES = ["walk", "transit", "taxi", "car", "transfer"]


def upgrade() -> None:
    allowed = ", ".join(f"'{m}'" for m in MODES)
    op.add_column("day_plans", sa.Column("day_mode", sa.String(16)))
    op.add_column(
        "day_plans",
        sa.Column("leg_modes", JSONB(), nullable=False, server_default="{}"),
    )
    # the metadata naming convention prefixes "ck_day_plans_" to this name
    op.create_check_constraint(
        "day_mode", "day_plans", f"day_mode IS NULL OR day_mode IN ({allowed})"
    )

    op.add_column("plan_items", sa.Column("visited_at", sa.DateTime(timezone=True)))

    # an edit renumbers the items of a day inside one transaction
    op.drop_constraint("uq_plan_items_position", "plan_items", type_="unique")
    op.create_unique_constraint(
        "uq_plan_items_position", "plan_items", ["day_plan_id", "position"],
        deferrable=True, initially="DEFERRED",
    )

    op.create_table(
        "plan_edits",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("trip_id", sa.Uuid(), sa.ForeignKey("trips.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("client_id", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.UniqueConstraint("trip_id", "client_id", name="uq_plan_edits_client"),
    )
    op.create_index("ix_plan_edits_trip_id", "plan_edits", ["trip_id"])


def downgrade() -> None:
    op.drop_table("plan_edits")
    op.drop_constraint("uq_plan_items_position", "plan_items", type_="unique")
    op.create_unique_constraint(
        "uq_plan_items_position", "plan_items", ["day_plan_id", "position"]
    )
    op.drop_column("plan_items", "visited_at")
    op.drop_column("day_plans", "leg_modes")
    op.drop_column("day_plans", "day_mode")  # takes its CHECK constraint with it
