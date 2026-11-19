"""Trip, wishes, lodging, day plans and their items (SSOT §9)."""

import datetime as dt
import uuid
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin
from app.models.enums import (
    BudgetScope,
    BudgetSegment,
    Currency,
    ItemKind,
    ItemStatus,
    Language,
    LodgingMode,
    Pace,
    StaySource,
    Transport,
    TravelMode,
    WishKind,
    WishStatus,
)
from app.models.place import Place
from app.models.types import str_enum


class Trip(TimestampMixin, Base):
    """One visit. Anonymous until the tourist signs in and saves it (`user_id` is NULL and the
    app holds `claim_token`; only its hash is stored)."""

    __tablename__ = "trips"
    __table_args__ = (CheckConstraint("days BETWEEN 1 AND 30", name="days"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    claim_token_hash: Mapped[str | None] = mapped_column(String(64))
    saved_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    start_date: Mapped[dt.date | None] = mapped_column(Date)
    days: Mapped[int] = mapped_column(Integer)

    currency: Mapped[Currency] = mapped_column(str_enum(Currency), default=Currency.KZT)
    budget_amount: Mapped[int | None] = mapped_column(Integer)  # in `currency`
    budget_scope: Mapped[BudgetScope] = mapped_column(
        str_enum(BudgetScope), default=BudgetScope.trip
    )
    budget_includes_lodging: Mapped[bool] = mapped_column(Boolean, default=True)
    budget_total_kzt: Mapped[int | None] = mapped_column(Integer)
    daily_budget_kzt: Mapped[int | None] = mapped_column(Integer)  # spending money, no lodging
    segment: Mapped[BudgetSegment] = mapped_column(
        str_enum(BudgetSegment), default=BudgetSegment.mid
    )

    lodging_mode: Mapped[LodgingMode] = mapped_column(
        str_enum(LodgingMode), default=LodgingMode.ignore
    )
    styles: Mapped[list[str]] = mapped_column(ARRAY(String(24)), default=list, server_default="{}")
    pace: Mapped[Pace] = mapped_column(str_enum(Pace), default=Pace.calm)
    transport: Mapped[Transport] = mapped_column(
        str_enum(Transport, 16), default=Transport.walk_transit
    )
    quiet_mode: Mapped[bool] = mapped_column(Boolean, default=False)
    is_top_route: Mapped[bool] = mapped_column(Boolean, default=False)
    language: Mapped[Language] = mapped_column(str_enum(Language), default=Language.en)

    warnings: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default="[]")
    generation_ms: Mapped[int | None] = mapped_column(Integer)
    generator_version: Mapped[str] = mapped_column(String(16), default="1")

    wishes: Mapped[list["TripWish"]] = relationship(
        back_populates="trip", cascade="all, delete-orphan", order_by="TripWish.id"
    )
    stays: Mapped[list["Stay"]] = relationship(
        back_populates="trip", cascade="all, delete-orphan", order_by="Stay.first_night"
    )
    day_plans: Mapped[list["DayPlan"]] = relationship(
        back_populates="trip", cascade="all, delete-orphan", order_by="DayPlan.day_index"
    )


class TripWish(Base):
    """A place or dish the tourist asked for (onboarding steps 4-5); the plan must include it or
    say why it did not fit."""

    __tablename__ = "trip_wishes"
    __table_args__ = (
        CheckConstraint(
            "(place_id IS NOT NULL AND dish_id IS NULL)"
            " OR (place_id IS NULL AND dish_id IS NOT NULL)",
            name="one_target",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    trip_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("trips.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[WishKind] = mapped_column(str_enum(WishKind))
    place_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("places.id", ondelete="CASCADE")
    )
    dish_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("dishes.id", ondelete="CASCADE")
    )
    status: Mapped[WishStatus] = mapped_column(str_enum(WishStatus), default=WishStatus.planned)
    unplaced_reason: Mapped[str | None] = mapped_column(String(24))

    trip: Mapped[Trip] = relationship(back_populates="wishes")


class Stay(Base):
    """Where the tourist sleeps. Nights are 0-based: night 0 is the first night."""

    __tablename__ = "stays"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    trip_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("trips.id", ondelete="CASCADE"), index=True
    )
    place_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("places.id", ondelete="SET NULL")
    )
    address: Mapped[str | None] = mapped_column(String(255))
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    geocoded: Mapped[bool] = mapped_column(Boolean, default=False)
    first_night: Mapped[int] = mapped_column(Integer, default=0)
    last_night: Mapped[int | None] = mapped_column(Integer)  # NULL = until the end
    price_per_night_kzt: Mapped[int] = mapped_column(Integer)
    source: Mapped[StaySource] = mapped_column(str_enum(StaySource), default=StaySource.own)

    trip: Mapped[Trip] = relationship(back_populates="stays")


class DayPlan(TimestampMixin, Base):
    __tablename__ = "day_plans"
    __table_args__ = (UniqueConstraint("trip_id", "day_index", name="uq_day_plans_day"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    trip_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("trips.id", ondelete="CASCADE"), index=True
    )
    day_index: Mapped[int] = mapped_column(Integer)
    date: Mapped[dt.date | None] = mapped_column(Date)
    stay_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("stays.id", ondelete="SET NULL")
    )
    segment: Mapped[BudgetSegment] = mapped_column(str_enum(BudgetSegment))
    theme: Mapped[str] = mapped_column(String(24), default="mixed")
    is_excursion: Mapped[bool] = mapped_column(Boolean, default=False)
    overnight: Mapped[bool] = mapped_column(Boolean, default=False)
    weather: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    base_lat: Mapped[float] = mapped_column(Float)
    base_lon: Mapped[float] = mapped_column(Float)

    entry_kzt: Mapped[int] = mapped_column(Integer, default=0)
    food_kzt: Mapped[int] = mapped_column(Integer, default=0)
    transport_kzt: Mapped[int] = mapped_column(Integer, default=0)
    lodging_kzt: Mapped[int] = mapped_column(Integer, default=0)

    # Leg from the stay to the first point; the other legs live on the items.
    depart_mode: Mapped[TravelMode | None] = mapped_column(str_enum(TravelMode))
    depart_minutes: Mapped[int | None] = mapped_column(Integer)
    depart_distance_m: Mapped[int | None] = mapped_column(Integer)
    depart_cost_kzt: Mapped[int | None] = mapped_column(Integer)

    # +1 on every edit that changes the plan (not on visited / skipped marks): an offline edit is
    # accepted only against the version it was made on.
    version: Mapped[int] = mapped_column(Integer, default=1)
    # The tourist's own transport choices: one mode for the whole day, and single legs keyed
    # "base>12" / "12>15" / "15>base" (place ids) so they survive re-ordering. NULL / {} = default.
    day_mode: Mapped[TravelMode | None] = mapped_column(str_enum(TravelMode))
    leg_modes: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")

    # Phase 4. `weather` is the city's; `cell_weather` the other cells' (mountains, other towns)
    # as {cell key: weather}. `weather_score` is the mean Weather score of the day's points when
    # the plan was last made or answered; the forecast is compared with it.
    cell_weather: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default="{}"
    )
    weather_score: Mapped[float | None] = mapped_column(Float)
    weather_checked_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    trip: Mapped[Trip] = relationship(back_populates="day_plans")
    items: Mapped[list["PlanItem"]] = relationship(
        back_populates="day", cascade="all, delete-orphan", order_by="PlanItem.position"
    )


class PlanItem(Base):
    __tablename__ = "plan_items"
    # Deferred: an edit renumbers a day's items inside one transaction.
    __table_args__ = (
        UniqueConstraint(
            "day_plan_id", "position", name="uq_plan_items_position",
            deferrable=True, initially="DEFERRED",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    day_plan_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("day_plans.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)
    # A planned place must not vanish from under a tourist: unpublish instead of deleting.
    place_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("places.id", ondelete="RESTRICT"), index=True
    )
    kind: Mapped[ItemKind] = mapped_column(str_enum(ItemKind))
    meal: Mapped[str | None] = mapped_column(String(8))  # lunch | dinner
    start_minute: Mapped[int] = mapped_column(Integer)  # from midnight, Asia/Almaty
    duration_min: Mapped[int] = mapped_column(Integer)
    is_mandatory: Mapped[bool] = mapped_column(Boolean, default=False)
    cost_kzt: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[ItemStatus] = mapped_column(str_enum(ItemStatus), default=ItemStatus.planned)
    visited_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    reason_code: Mapped[str] = mapped_column(String(24), default="popular")
    reason_params: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    alternatives: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, server_default="[]"
    )

    next_mode: Mapped[TravelMode | None] = mapped_column(str_enum(TravelMode))
    next_minutes: Mapped[int | None] = mapped_column(Integer)
    next_distance_m: Mapped[int | None] = mapped_column(Integer)
    next_cost_kzt: Mapped[int | None] = mapped_column(Integer)

    day: Mapped[DayPlan] = relationship(back_populates="items")
    place: Mapped[Place] = relationship()


class PlanEdit(Base):
    """An edit batch that was applied. The app sends the same batch again when an answer got lost
    (bad network); the second one finds its `client_id` here and changes nothing."""

    __tablename__ = "plan_edits"
    __table_args__ = (UniqueConstraint("trip_id", "client_id", name="uq_plan_edits_client"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    trip_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("trips.id", ondelete="CASCADE"), index=True
    )
    client_id: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
