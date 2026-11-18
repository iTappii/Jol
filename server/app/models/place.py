from typing import Any

from geoalchemy2 import Geography
from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    Computed,
    Float,
    ForeignKey,
    Identity,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin
from app.models.enums import BudgetSegment, Language, PlaceCategory, WeatherType
from app.models.types import str_enum

place_dishes = Table(
    "place_dishes",
    Base.metadata,
    Column("place_id", ForeignKey("places.id", ondelete="CASCADE"), primary_key=True),
    Column("dish_id", ForeignKey("dishes.id", ondelete="CASCADE"), primary_key=True),
)

#: Fields an editor must fill before a place counts as done (phase 1 acceptance: ~150 places).
EDITORIAL_FIELDS = (
    "name_en", "name_ru", "description_en", "description_ru", "category", "weather_type",
    "segment", "avg_check_kzt", "opening_hours", "visit_duration_min", "photo_urls", "tags",
)


class Place(TimestampMixin, Base):
    """SSOT §9 Place. Imported from OSM (osm_type/osm_id kept), then edited by hand."""

    __tablename__ = "places"
    __table_args__ = (UniqueConstraint("osm_type", "osm_id", name="uq_places_osm"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    slug: Mapped[str] = mapped_column(String(120), unique=True)
    osm_type: Mapped[str | None] = mapped_column(String(8))  # node | way | relation
    osm_id: Mapped[int | None] = mapped_column(BigInteger)
    dgis_id: Mapped[str | None] = mapped_column(String(32))

    name_en: Mapped[str] = mapped_column(String(200))
    name_ru: Mapped[str] = mapped_column(String(200))
    description_en: Mapped[str | None] = mapped_column(Text)
    description_ru: Mapped[str | None] = mapped_column(Text)

    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    # Derived from lat/lon by PostgreSQL, so editors only ever touch two numbers.
    location: Mapped[Any] = mapped_column(
        Geography("POINT", srid=4326, spatial_index=False),
        Computed("(ST_SetSRID(ST_MakePoint(lon, lat), 4326))::geography", persisted=True),
        deferred=True,
    )
    altitude_m: Mapped[int | None] = mapped_column(Integer)

    category: Mapped[PlaceCategory] = mapped_column(str_enum(PlaceCategory, 24))
    tags: Mapped[list[str]] = mapped_column(ARRAY(String(40)), default=list, server_default="{}")
    weather_type: Mapped[WeatherType] = mapped_column(
        str_enum(WeatherType), default=WeatherType.mixed
    )
    segment: Mapped[BudgetSegment | None] = mapped_column(str_enum(BudgetSegment))
    avg_check_kzt: Mapped[int | None] = mapped_column(Integer)  # food / typical spend per person
    entry_price_kzt: Mapped[int | None] = mapped_column(Integer)  # ticket, 0 = free
    opening_hours: Mapped[str | None] = mapped_column(String(255))  # OSM syntax
    visit_duration_min: Mapped[int | None] = mapped_column(Integer)
    remoteness: Mapped[float | None] = mapped_column(Float)  # 0 = city, 1 = far from roads
    is_day_trip: Mapped[bool] = mapped_column(Boolean, default=False)  # takes a whole day
    rating: Mapped[float | None] = mapped_column(Float)  # 0–5, editorial until reviews
    photo_urls: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default="{}")

    address: Mapped[str | None] = mapped_column(String(255))
    website: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(64))

    is_published: Mapped[bool] = mapped_column(Boolean, default=False)

    dishes: Mapped[list["Dish"]] = relationship(
        secondary=place_dishes, back_populates="places", order_by="Dish.name_en"
    )

    def name(self, lang: Language) -> str:
        primary, fallback = (self.name_ru, self.name_en) if lang == Language.ru else (
            self.name_en, self.name_ru)
        return primary or fallback

    def description(self, lang: Language) -> str | None:
        primary, fallback = (
            (self.description_ru, self.description_en)
            if lang == Language.ru
            else (self.description_en, self.description_ru)
        )
        return primary or fallback

    def missing_fields(self) -> list[str]:
        return [f for f in EDITORIAL_FIELDS if getattr(self, f) in (None, "", [])]

    @property
    def completeness(self) -> str:
        """Shown in the admin list: how far the editor is with this place."""
        missing = self.missing_fields()
        return "complete" if not missing else f"{len(missing)} missing"

    def __str__(self) -> str:
        return f"{self.name_ru} / {self.name_en}"


class Dish(Base):
    """SSOT §9 Dish, many-to-many with Place."""

    __tablename__ = "dishes"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    slug: Mapped[str] = mapped_column(String(60), unique=True)
    name_en: Mapped[str] = mapped_column(String(120))
    name_ru: Mapped[str] = mapped_column(String(120))
    description_en: Mapped[str | None] = mapped_column(Text)
    description_ru: Mapped[str | None] = mapped_column(Text)
    photo_url: Mapped[str | None] = mapped_column(Text)

    places: Mapped[list[Place]] = relationship(
        secondary=place_dishes, back_populates="dishes"
    )

    def name(self, lang: Language) -> str:
        return (self.name_ru if lang == Language.ru else self.name_en) or self.name_en

    def description(self, lang: Language) -> str | None:
        primary = self.description_ru if lang == Language.ru else self.description_en
        return primary or self.description_en

    def __str__(self) -> str:
        return f"{self.name_ru} / {self.name_en}"
