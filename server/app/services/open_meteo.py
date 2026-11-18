"""Open-Meteo forecast for the trip dates (one request at generation time; the regular refresh
job comes in phase 4)."""

import logging
from datetime import date, timedelta
from typing import Protocol

import httpx

from app.core.config import Settings
from app.domain.trip.config import RouteConfig
from app.domain.trip.types import DayWeather
from app.domain.trip.weather import parse_open_meteo_daily

log = logging.getLogger("jol.weather")

DAILY = ",".join([
    "weather_code", "temperature_2m_max", "temperature_2m_min", "precipitation_probability_max",
    "wind_speed_10m_max", "wind_gusts_10m_max",
])


class WeatherProvider(Protocol):
    def forecast(self, start: date | None, days: int, today: date) -> tuple[
        dict[date, DayWeather], bool]:
        """(forecast by date, ok). ok=False means the request failed and climate norms are used."""


class OpenMeteo:
    def __init__(self, settings: Settings, cfg: RouteConfig,
                 client: httpx.Client | None = None) -> None:
        self.s = settings
        self.cfg = cfg
        self.client = client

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
            client = self.client or httpx.Client(timeout=self.s.open_meteo_timeout_s)
            resp = client.get(self.s.open_meteo_url, params=params)
            resp.raise_for_status()
            return parse_open_meteo_daily(resp.json(), self.cfg), True
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("Open-Meteo unavailable, using climate norms: %s", exc)
            return {}, False
