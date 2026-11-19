"""Open-Meteo: the forecast for the trip at generation time and the regular refreshes of phase 4
(SSOT §5): current weather every 30 minutes, hourly forecast every 3 hours, the trip forecast
every evening. Mountain places are asked by their cell's coordinates *and altitude*, so
Shymbulak is not judged by the weather of the city.

Every method answers `(data, ok)`: `ok=False` means the request failed and nothing came back;
callers keep what they had (or the climate norm) and never raise."""

import logging
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

import httpx
import yaml

from app.core.config import Settings
from app.domain.trip.config import RouteConfig
from app.domain.trip.types import Condition, DayWeather, HourWeather
from app.domain.trip.weather import (
    Cell,
    parse_open_meteo_current,
    parse_open_meteo_daily,
    parse_open_meteo_hourly,
    typical_day,
    typical_hour,
)

log = logging.getLogger("jol.weather")

DAILY = ",".join([
    "weather_code", "temperature_2m_max", "temperature_2m_min", "precipitation_probability_max",
    "wind_speed_10m_max", "wind_gusts_10m_max",
])
HOURLY = ",".join([
    "weather_code", "temperature_2m", "precipitation_probability", "wind_speed_10m",
    "wind_gusts_10m",
])
CURRENT = ",".join([
    "temperature_2m", "precipitation", "weather_code", "wind_speed_10m", "wind_gusts_10m",
])
CHUNK = 40  # locations per request


class WeatherProvider(Protocol):
    def forecast(self, start: date | None, days: int, today: date) -> tuple[
        dict[date, DayWeather], bool]:
        """The city's forecast for the trip dates (phase 2). ok=False: use climate norms."""

    def daily_cells(self, cells: list[Cell], today: date
                    ) -> tuple[dict[str, dict[date, DayWeather]], bool]:
        """Up to `forecast_days` of daily forecast for each cell."""

    def hourly_cells(self, cells: list[Cell], today: date
                     ) -> tuple[dict[str, list[HourWeather]], bool]:
        """The next three days by the hour for each cell."""

    def current_cells(self, cells: list[Cell]) -> tuple[dict[str, HourWeather], bool]:
        """The weather right now at each cell."""


class OpenMeteo:
    def __init__(self, settings: Settings, cfg: RouteConfig,
                 client: httpx.Client | None = None) -> None:
        self.s = settings
        self.cfg = cfg
        self.client = client

    # -- the trip's city forecast (phase 2) ----------

    def forecast(self, start: date | None, days: int, today: date
                 ) -> tuple[dict[date, DayWeather], bool]:
        if start is None:
            return {}, True
        end = start + timedelta(days=days - 1)
        horizon = today + timedelta(days=self.cfg.weather_classify.forecast_days - 1)
        first, last = max(start, today), min(end, horizon)
        if first > last:  # entirely beyond the forecast horizon (or in the past)
            return {}, True
        params = {
            "latitude": self.cfg.day.center[0],
            "longitude": self.cfg.day.center[1],
            "daily": DAILY,
            "timezone": "Asia/Almaty",
            "wind_speed_unit": "ms",
            "start_date": first.isoformat(),
            "end_date": last.isoformat(),
        }
        try:
            resp = self._client().get(self.s.open_meteo_url, params=params)
            resp.raise_for_status()
            return parse_open_meteo_daily(resp.json(), self.cfg), True
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("Open-Meteo unavailable, using climate norms: %s", exc)
            return {}, False

    # -- cells (phase 4) ----------

    def daily_cells(self, cells: list[Cell], today: date
                    ) -> tuple[dict[str, dict[date, DayWeather]], bool]:
        extra = {"daily": DAILY, "forecast_days": self.cfg.weather_classify.forecast_days}
        return self._cells(cells, extra, lambda p: parse_open_meteo_daily(p, self.cfg))

    def hourly_cells(self, cells: list[Cell], today: date
                     ) -> tuple[dict[str, list[HourWeather]], bool]:
        extra = {"hourly": HOURLY, "forecast_days": 3}
        return self._cells(cells, extra, lambda p: parse_open_meteo_hourly(p, self.cfg))

    def current_cells(self, cells: list[Cell]) -> tuple[dict[str, HourWeather], bool]:
        data, ok = self._cells(
            cells, {"current": CURRENT}, lambda p: parse_open_meteo_current(p, self.cfg)
        )
        return {k: v for k, v in data.items() if v is not None}, ok

    def _cells(self, cells: list[Cell], extra: dict[str, Any], parse) -> tuple[dict, bool]:  # noqa: ANN001
        """One request per chunk of cells; a failed chunk is skipped, the rest still count."""
        out: dict[str, Any] = {}
        ok = True
        for i in range(0, len(cells), CHUNK):
            chunk = cells[i:i + CHUNK]
            params = {
                "latitude": ",".join(str(c.lat) for c in chunk),
                "longitude": ",".join(str(c.lon) for c in chunk),
                "elevation": ",".join(str(c.altitude_m) for c in chunk),
                "timezone": "Asia/Almaty",
                "wind_speed_unit": "ms",
                **extra,
            }
            try:
                resp = self._client().get(self.s.open_meteo_url, params=params)
                resp.raise_for_status()
                body = resp.json()
                parts = body if isinstance(body, list) else [body]
                if len(parts) != len(chunk):
                    raise ValueError(f"asked for {len(chunk)} places, got {len(parts)}")
                for cell, part in zip(chunk, parts, strict=True):
                    out[cell.key] = parse(part)
            except (httpx.HTTPError, ValueError) as exc:
                log.warning("Open-Meteo unavailable for %d cells: %s", len(chunk), exc)
                ok = False
        return out, ok

    def _client(self) -> httpx.Client:
        return self.client or httpx.Client(timeout=self.s.open_meteo_timeout_s)


class OverrideWeather:
    """Forecast substitution for staging and demos ("the Sunday forecast says storm"): wraps a real
    provider and replaces what a YAML file names. Never used in production (see `get_weather`).

        daily:                      # every cell, unless `by_cell` names the cell
          "2026-11-21": rain
        by_cell:
          "43.25:77.00:2400":      # Shymbulak
            daily: {"2026-11-21": storm}
            current: storm
        current: rain
    """

    def __init__(self, base: WeatherProvider, path: str) -> None:
        self.base = base
        self.spec: dict[str, Any] = yaml.safe_load(Path(path).read_text()) or {}

    def _day(self, key: str, d: date, fallback: DayWeather | None) -> DayWeather | None:
        by_cell = (self.spec.get("by_cell") or {}).get(key) or {}
        name = (by_cell.get("daily") or {}).get(d.isoformat()) or (
            (self.spec.get("daily") or {}).get(d.isoformat()))
        return typical_day(Condition(name)) if name else fallback

    def forecast(self, start, days, today):  # noqa: ANN001
        data, ok = self.base.forecast(start, days, today)
        data = dict(data)
        for i in range(days if start else 0):
            d = start + timedelta(days=i)
            override = (self.spec.get("daily") or {}).get(d.isoformat())
            if override:
                data[d] = typical_day(Condition(override))
        return data, ok

    def daily_cells(self, cells, today):  # noqa: ANN001
        data, ok = self.base.daily_cells(cells, today)
        out = {}
        for cell in cells:
            days = dict(data.get(cell.key, {}))
            for i in range(14):
                d = today + timedelta(days=i)
                value = self._day(cell.key, d, days.get(d))
                if value is not None:
                    days[d] = value
            out[cell.key] = days
        return out, True if out else ok

    def hourly_cells(self, cells, today):  # noqa: ANN001
        data, ok = self.base.hourly_cells(cells, today)
        out = {}
        for cell in cells:
            hours = list(data.get(cell.key, []))
            for d in {today + timedelta(days=i) for i in range(3)}:
                day_override = self._day(cell.key, d, None)
                if day_override is None:
                    continue
                hours = [h for h in hours if h.at.date() != d]
                hours += [typical_hour(day_override.condition, datetime(d.year, d.month, d.day, h))
                          for h in range(24)]
            out[cell.key] = sorted(hours, key=lambda h: h.at)
        return out, ok

    def current_cells(self, cells):  # noqa: ANN001
        data, ok = self.base.current_cells(cells)
        out = dict(data)
        now = datetime.now()
        for cell in cells:
            by_cell = (self.spec.get("by_cell") or {}).get(cell.key) or {}
            name = by_cell.get("current") or self.spec.get("current")
            if name:
                out[cell.key] = typical_hour(Condition(name), now)
        return out, ok


def build_weather_provider(settings: Settings, cfg: RouteConfig) -> WeatherProvider:
    """Open-Meteo, with the staging override file on top when one is configured."""
    provider: WeatherProvider = OpenMeteo(settings, cfg)
    if settings.weather_override_file and settings.environment != "production":
        log.warning("weather override file in use: %s", settings.weather_override_file)
        provider = OverrideWeather(provider, settings.weather_override_file)
    return provider
