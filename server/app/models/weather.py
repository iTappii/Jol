"""Forecasts by cell and the proposals the weather produces (SSOT §5, phase 4)."""

import datetime as dt
import uuid
from typing import Any

from sqlalchemy import (
    BigInteger,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.enums import ProposalKind, ProposalStatus, SnapshotKind
from app.models.types import str_enum


class WeatherCell(Base):
    """A square of the grid at an altitude band (see `domain.trip.weather.cell_for`)."""

    __tablename__ = "weather_cells"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    key: Mapped[str] = mapped_column(String(40), unique=True)
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    altitude_m: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class WeatherSnapshot(Base):
    """The latest current / hourly / daily forecast of a cell, replaced by each refresh."""

    __tablename__ = "weather_snapshots"
    __table_args__ = (UniqueConstraint("cell_id", "kind", name="uq_weather_snapshots_cell"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    cell_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("weather_cells.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[SnapshotKind] = mapped_column(str_enum(SnapshotKind))
    fetched_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    payload: Mapped[Any] = mapped_column(JSONB)


class PlanProposal(Base):
    """A change the weather suggests. The plan never changes until the tourist accepts it."""

    __tablename__ = "plan_proposals"
    __table_args__ = (
        Index("ix_plan_proposals_trip_status", "trip_id", "status"),
        Index(
            "ix_plan_proposals_open", "trip_id", "kind", "day_id",
            postgresql_where=text("status = 'proposed'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    trip_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("trips.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[ProposalKind] = mapped_column(str_enum(ProposalKind, 24))
    status: Mapped[ProposalStatus] = mapped_column(
        str_enum(ProposalStatus), default=ProposalStatus.proposed
    )
    # The day the proposal is about (the "worse" day of a swap); NULL once the day is gone.
    day_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("day_plans.id", ondelete="CASCADE")
    )
    # Everything needed to apply and to describe it; see services/adapt.py.
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    expires_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    notified_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
