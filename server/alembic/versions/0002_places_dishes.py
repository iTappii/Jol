"""Places and dishes with PostGIS indexes (phase 1)

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-18
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CATEGORIES = [
    "attraction", "museum", "theatre", "park", "nature", "viewpoint", "ski_resort", "cable_car",
    "activity", "monument", "religious", "market", "mall", "restaurant", "cafe", "bar", "other",
]


def _in(column: str, values: list[str], nullable: bool = False) -> sa.CheckConstraint:
    allowed = ", ".join(f"'{v}'" for v in values)
    expr = f"{column} IN ({allowed})"
    if nullable:
        expr = f"{column} IS NULL OR {expr}"
    return sa.CheckConstraint(expr, name=column)


def upgrade() -> None:
    op.create_table(
        "places",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("slug", sa.String(120), nullable=False, unique=True),
        sa.Column("osm_type", sa.String(8)),
        sa.Column("osm_id", sa.BigInteger()),
        sa.Column("dgis_id", sa.String(32)),
        sa.Column("name_en", sa.String(200), nullable=False),
        sa.Column("name_ru", sa.String(200), nullable=False),
        sa.Column("description_en", sa.Text()),
        sa.Column("description_ru", sa.Text()),
        sa.Column("lat", sa.Float(), nullable=False),
        sa.Column("lon", sa.Float(), nullable=False),
        sa.Column("altitude_m", sa.Integer()),
        sa.Column("category", sa.String(24), nullable=False),
        sa.Column("tags", ARRAY(sa.String(40)), nullable=False, server_default="{}"),
        sa.Column("weather_type", sa.String(16), nullable=False, server_default="mixed"),
        sa.Column("segment", sa.String(16)),
        sa.Column("avg_check_kzt", sa.Integer()),
        sa.Column("entry_price_kzt", sa.Integer()),
        sa.Column("opening_hours", sa.String(255)),
        sa.Column("visit_duration_min", sa.Integer()),
        sa.Column("remoteness", sa.Float()),
        sa.Column("is_day_trip", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("rating", sa.Float()),
        sa.Column("photo_urls", ARRAY(sa.Text()), nullable=False, server_default="{}"),
        sa.Column("address", sa.String(255)),
        sa.Column("website", sa.String(255)),
        sa.Column("phone", sa.String(64)),
        sa.Column("is_published", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.UniqueConstraint("osm_type", "osm_id", name="uq_places_osm"),
        _in("category", CATEGORIES),
        _in("weather_type", ["indoor", "outdoor", "mixed"]),
        _in("segment", ["economy", "mid", "premium"], nullable=True),
        _in("osm_type", ["node", "way", "relation"], nullable=True),
        sa.CheckConstraint("lat BETWEEN -90 AND 90 AND lon BETWEEN -180 AND 180", name="coords"),
        sa.CheckConstraint("remoteness IS NULL OR remoteness BETWEEN 0 AND 1", name="remoteness"),
        sa.CheckConstraint("rating IS NULL OR rating BETWEEN 0 AND 5", name="rating"),
    )
    # Geography point derived from lat/lon: editors and the importer only write two floats.
    op.execute(
        "ALTER TABLE places ADD COLUMN location geography(Point, 4326) "
        "GENERATED ALWAYS AS ((ST_SetSRID(ST_MakePoint(lon, lat), 4326))::geography) STORED"
    )
    op.execute("CREATE INDEX ix_places_location ON places USING gist (location)")
    op.execute("CREATE INDEX ix_places_tags ON places USING gin (tags)")
    op.execute("CREATE INDEX ix_places_name_en_trgm ON places USING gin (name_en gin_trgm_ops)")
    op.execute("CREATE INDEX ix_places_name_ru_trgm ON places USING gin (name_ru gin_trgm_ops)")
    op.create_index("ix_places_published_category", "places", ["is_published", "category"])

    op.create_table(
        "dishes",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("slug", sa.String(60), nullable=False, unique=True),
        sa.Column("name_en", sa.String(120), nullable=False),
        sa.Column("name_ru", sa.String(120), nullable=False),
        sa.Column("description_en", sa.Text()),
        sa.Column("description_ru", sa.Text()),
        sa.Column("photo_url", sa.Text()),
    )
    op.create_table(
        "place_dishes",
        sa.Column("place_id", sa.BigInteger(),
                  sa.ForeignKey("places.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("dish_id", sa.BigInteger(),
                  sa.ForeignKey("dishes.id", ondelete="CASCADE"), primary_key=True),
    )
    op.create_index("ix_place_dishes_dish_id", "place_dishes", ["dish_id"])


def downgrade() -> None:
    op.drop_table("place_dishes")
    op.drop_table("dishes")
    op.drop_table("places")
