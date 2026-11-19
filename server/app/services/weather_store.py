"""Forecast snapshots per cell: what the refresh jobs save and the triggers, the "best time"
and the banner read (phase 4)."""

from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.trip.config import RouteConfig
from app.domain.trip.types import DayWeather, HourWeather
from app.domain.trip.weather import (
    Cell,
    cell_for,
    city_cell,
    day_weather_from_dict,
    day_weather_to_dict,
    hour_from_dict,
    hour_to_dict,
)
from app.models import Place, WeatherCell, WeatherSnapshot
from app.models.enums import SnapshotKind


def active_cells(db: Session, cfg: RouteConfig) -> list[Cell]:
    """The city plus the cell of every published place: the weather worth keeping."""
    cells = {c.key: c for c in [city_cell(cfg)]}
    rows = db.execute(
        select(Place.lat, Place.lon, Place.altitude_m).where(Place.is_published.is_(True))
    )
    for lat, lon, alt in rows:
        c = cell_for(cfg, lat, lon, alt)
        cells[c.key] = c
    return list(cells.values())


def ensure_cells(db: Session, cells: list[Cell]) -> dict[str, WeatherCell]:
    keys = [c.key for c in cells]
    rows = {r.key: r for r in db.scalars(select(WeatherCell).where(WeatherCell.key.in_(keys)))}
    for c in cells:
        if c.key not in rows:
            rows[c.key] = WeatherCell(key=c.key, lat=c.lat, lon=c.lon, altitude_m=c.altitude_m)
            db.add(rows[c.key])
    db.flush()
    return rows


def save_snapshot(
    db: Session, cell: WeatherCell, kind: SnapshotKind, payload: object, now: datetime
) -> None:
    row = db.scalar(select(WeatherSnapshot).where(
        WeatherSnapshot.cell_id == cell.id, WeatherSnapshot.kind == kind))
    if row is None:
        db.add(WeatherSnapshot(cell_id=cell.id, kind=kind, fetched_at=now, payload=payload))
    else:
        row.payload, row.fetched_at = payload, now


def _load(db: Session, kind: SnapshotKind, keys: list[str] | None
          ) -> dict[str, tuple[object, datetime]]:
    q = (select(WeatherCell.key, WeatherSnapshot.payload, WeatherSnapshot.fetched_at)
         .join(WeatherSnapshot, WeatherSnapshot.cell_id == WeatherCell.id)
         .where(WeatherSnapshot.kind == kind))
    if keys is not None:
        q = q.where(WeatherCell.key.in_(keys))
    return {key: (payload, at) for key, payload, at in db.execute(q)}


def load_daily(db: Session, keys: list[str] | None = None) -> dict[str, dict[date, DayWeather]]:
    return {
        key: {date.fromisoformat(d): day_weather_from_dict(v) for d, v in payload.items()}
        for key, (payload, _) in _load(db, SnapshotKind.daily, keys).items()
    }


def load_hourly(db: Session, keys: list[str] | None = None) -> dict[str, list[HourWeather]]:
    return {
        key: [hour_from_dict(h) for h in payload]
        for key, (payload, _) in _load(db, SnapshotKind.hourly, keys).items()
    }


def load_current(db: Session, keys: list[str] | None = None
                 ) -> dict[str, tuple[HourWeather, datetime]]:
    return {
        key: (hour_from_dict(payload), at)
        for key, (payload, at) in _load(db, SnapshotKind.current, keys).items()
    }


def refresh(db: Session, provider, cfg: RouteConfig, kind: SnapshotKind, today: date,  # noqa: ANN001
            now: datetime) -> bool:
    """Asks the provider for every active cell and keeps the answer. Cells the provider could not
    answer keep their previous snapshot. Returns provider's ok."""
    cells = active_cells(db, cfg)
    rows = ensure_cells(db, cells)
    if kind is SnapshotKind.daily:
        data, ok = provider.daily_cells(cells, today)
        payloads = {k: {d.isoformat(): day_weather_to_dict(w) for d, w in v.items()}
                    for k, v in data.items() if v}
    elif kind is SnapshotKind.hourly:
        data, ok = provider.hourly_cells(cells, today)
        payloads = {k: [hour_to_dict(h) for h in v] for k, v in data.items() if v}
    else:
        data, ok = provider.current_cells(cells)
        payloads = {k: hour_to_dict(v) for k, v in data.items() if v is not None}
    for key, payload in payloads.items():
        save_snapshot(db, rows[key], kind, payload, now)
    db.commit()
    return ok
