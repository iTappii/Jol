"""Weather classification and the Weather score (SSOT §5). Pure functions; the HTTP call to
Open-Meteo lives in app/services/open_meteo.py and feeds `parse_open_meteo_daily`."""

from datetime import date
from typing import Any

from app.domain.trip.config import RouteConfig
from app.domain.trip.types import Condition, DayWeather


def classify(
    cfg: RouteConfig,
    *,
    t_max: float | None,
    t_min: float | None,
    precip_prob: float | None,
    wind_ms: float | None,
    gust_ms: float | None = None,
    code: int | None = None,
) -> Condition:
    c = cfg.weather_classify
    if (code in c.storm_codes) or (gust_ms is not None and gust_ms >= c.storm_gust_ms):
        return Condition.storm
    wet = precip_prob > c.rain_precip_above if precip_prob is not None else code in c.rain_codes
    if wet:
        return Condition.rain
    if t_max is not None and t_min is not None and (t_max + t_min) / 2 < c.frost_below_c:
        return Condition.frost
    if t_max is not None and t_max > c.heat_above_c:
        return Condition.heat
    windy = wind_ms is not None and wind_ms >= c.wind_clear_below_ms
    damp = precip_prob is not None and precip_prob >= c.clear_precip_below
    return Condition.cloudy if (windy or damp) else Condition.clear


def weather_score(cfg: RouteConfig, condition: Condition, weather_type: str) -> float:
    return cfg.weather_scores[condition.value][weather_type]


def _num(values: list[Any], i: int) -> float | None:
    try:
        v = values[i]
    except (IndexError, TypeError):
        return None
    return None if v is None else float(v)


def parse_open_meteo_daily(payload: dict[str, Any], cfg: RouteConfig) -> dict[date, DayWeather]:
    """Open-Meteo `daily` block -> {date: DayWeather}. Missing days/fields are tolerated."""
    daily = payload.get("daily") or {}
    out: dict[date, DayWeather] = {}
    for i, raw in enumerate(daily.get("time") or []):
        try:
            day = date.fromisoformat(raw)
        except (TypeError, ValueError):
            continue
        t_max = _num(daily.get("temperature_2m_max", []), i)
        t_min = _num(daily.get("temperature_2m_min", []), i)
        prob = _num(daily.get("precipitation_probability_max", []), i)
        wind = _num(daily.get("wind_speed_10m_max", []), i)
        gust = _num(daily.get("wind_gusts_10m_max", []), i)
        code = _num(daily.get("weather_code", []), i)
        if t_max is None and prob is None and code is None:
            continue  # nothing usable for that day: fall back to climate
        code_i = int(code) if code is not None else None
        out[day] = DayWeather(
            source="forecast",
            condition=classify(
                cfg,
                t_max=t_max,
                t_min=t_min,
                precip_prob=prob,
                wind_ms=wind,
                gust_ms=gust,
                code=code_i,
            ),
            t_max=t_max,
            t_min=t_min,
            precip_prob=prob,
            wind_ms=wind,
            code=code_i,
        )
    return out


def climate_normal(cfg: RouteConfig, month: int) -> DayWeather:
    n = cfg.climate[month]
    return DayWeather(
        source="climate",
        condition=classify(
            cfg, t_max=n.t_max, t_min=n.t_min, precip_prob=n.precip_prob, wind_ms=n.wind_ms
        ),
        t_max=n.t_max,
        t_min=n.t_min,
        precip_prob=n.precip_prob,
        wind_ms=n.wind_ms,
    )


def weather_for_days(
    cfg: RouteConfig,
    start: date | None,
    days: int,
    forecast: dict[date, DayWeather],
    today: date,
) -> list[DayWeather]:
    """Forecast where we have it, the monthly climate norm elsewhere. With unknown dates every
    day gets the norm of the current month (no day is better than another)."""
    if start is None:
        return [climate_normal(cfg, today.month)] * days
    out = []
    for i in range(days):
        d = date.fromordinal(start.toordinal() + i)
        out.append(forecast.get(d) or climate_normal(cfg, d.month))
    return out
