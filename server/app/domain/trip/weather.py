"""Weather classification and the Weather score (SSOT §5). Pure functions; the HTTP call to
Open-Meteo lives in app/services/open_meteo.py and feeds `parse_open_meteo_daily`."""

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from app.domain.trip.config import RouteConfig
from app.domain.trip.types import Condition, DayWeather, HourWeather, PlaceInfo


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


def place_weather_score(cfg: RouteConfig, condition: Condition, place: PlaceInfo) -> float:
    """Weather score of one place: its tag-specific table when it has one (the Medeu rink), the
    general table by weather type otherwise."""
    for tag in sorted(place.tags):
        table = cfg.place_weather_overrides.get(tag)
        if table is not None:
            return table[condition.value]
    return weather_score(cfg, condition, place.weather_type)


# --- cells: where the weather is read ------------------------------------------------------------


@dataclass(frozen=True)
class Cell:
    """A square of the grid at an altitude band. Open-Meteo is asked for the cell's centre at the
    band's altitude, so every place in it shares one forecast."""

    key: str
    lat: float
    lon: float
    altitude_m: int


def cell_for(cfg: RouteConfig, lat: float, lon: float, altitude_m: int | None) -> Cell:
    c = cfg.cells
    alt = c.default_altitude_m if altitude_m is None else altitude_m
    band = int(alt / c.altitude_band_m + 0.5) * c.altitude_band_m
    glat = round(round(lat / c.grid_deg) * c.grid_deg, 4)
    glon = round(round(lon / c.grid_deg) * c.grid_deg, 4)
    return Cell(f"{glat:.2f}:{glon:.2f}:{band}", glat, glon, band)


def city_cell(cfg: RouteConfig) -> Cell:
    lat, lon = cfg.day.center
    return cell_for(cfg, lat, lon, None)


def place_cell(cfg: RouteConfig, place: PlaceInfo) -> Cell:
    return cell_for(cfg, place.point.lat, place.point.lon, place.altitude_m)


def condition_at(
    place: PlaceInfo, city: DayWeather, cells: dict[str, DayWeather], cfg: RouteConfig
) -> DayWeather:
    """The weather that counts for this place: its own cell when known, the city's otherwise."""
    return cells.get(place_cell(cfg, place).key) or city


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


# --- hourly and current weather -----------------------------------------------------------------


def _hour(cfg: RouteConfig, at: datetime, *, temp, prob, wind, gust, code, precip_mm=None
          ) -> HourWeather:  # noqa: ANN001
    if precip_prob_from_mm(precip_mm) is not None and prob is None:
        prob = precip_prob_from_mm(precip_mm)
    return HourWeather(
        at=at,
        condition=classify(cfg, t_max=temp, t_min=temp, precip_prob=prob, wind_ms=wind,
                           gust_ms=gust, code=code),
        temp=temp, precip_prob=prob, wind_ms=wind,
    )


def precip_prob_from_mm(mm: float | None) -> float | None:
    """The current-weather block has no probability, only what is falling now."""
    if mm is None:
        return None
    return 100.0 if mm >= 0.2 else None


def parse_open_meteo_hourly(payload: dict[str, Any], cfg: RouteConfig) -> list[HourWeather]:
    hourly = payload.get("hourly") or {}
    out: list[HourWeather] = []
    for i, raw in enumerate(hourly.get("time") or []):
        try:
            at = datetime.fromisoformat(raw)
        except (TypeError, ValueError):
            continue
        code = _num(hourly.get("weather_code", []), i)
        temp = _num(hourly.get("temperature_2m", []), i)
        prob = _num(hourly.get("precipitation_probability", []), i)
        if temp is None and prob is None and code is None:
            continue
        out.append(_hour(
            cfg, at, temp=temp, prob=prob, wind=_num(hourly.get("wind_speed_10m", []), i),
            gust=_num(hourly.get("wind_gusts_10m", []), i),
            code=int(code) if code is not None else None,
        ))
    return out


def parse_open_meteo_current(payload: dict[str, Any], cfg: RouteConfig) -> HourWeather | None:
    cur = payload.get("current") or {}
    try:
        at = datetime.fromisoformat(cur["time"])
    except (KeyError, TypeError, ValueError):
        return None
    code = cur.get("weather_code")
    temp = cur.get("temperature_2m")
    if temp is None and code is None:
        return None
    return _hour(
        cfg, at, temp=temp, prob=None, wind=cur.get("wind_speed_10m"),
        gust=cur.get("wind_gusts_10m"), code=int(code) if code is not None else None,
        precip_mm=cur.get("precipitation"),
    )


# --- storing forecasts as JSON ------------------------------------------------------------------


def day_weather_to_dict(w: DayWeather) -> dict[str, Any]:
    return {
        "source": w.source, "condition": w.condition.value, "t_max": w.t_max, "t_min": w.t_min,
        "precip_prob": w.precip_prob, "wind_ms": w.wind_ms, "code": w.code,
    }


def day_weather_from_dict(d: dict[str, Any]) -> DayWeather:
    return DayWeather(
        source=d.get("source", "climate"), condition=Condition(d.get("condition", "clear")),
        t_max=d.get("t_max"), t_min=d.get("t_min"), precip_prob=d.get("precip_prob"),
        wind_ms=d.get("wind_ms"), code=d.get("code"),
    )


def hour_to_dict(h: HourWeather) -> dict[str, Any]:
    return {
        "at": h.at.isoformat(), "condition": h.condition.value, "temp": h.temp,
        "precip_prob": h.precip_prob, "wind_ms": h.wind_ms,
    }


def hour_from_dict(d: dict[str, Any]) -> HourWeather:
    return HourWeather(
        at=datetime.fromisoformat(d["at"]), condition=Condition(d["condition"]),
        temp=d.get("temp"), precip_prob=d.get("precip_prob"), wind_ms=d.get("wind_ms"),
    )


# --- typical numbers per condition (override files, demos) ----------------------------------------

_TYPICAL: dict[Condition, dict[str, Any]] = {
    Condition.clear: dict(t_max=22, t_min=12, precip_prob=5, wind_ms=3),
    Condition.cloudy: dict(t_max=18, t_min=9, precip_prob=35, wind_ms=4),
    Condition.rain: dict(t_max=14, t_min=8, precip_prob=80, wind_ms=5),
    Condition.heat: dict(t_max=36, t_min=22, precip_prob=0, wind_ms=2),
    Condition.frost: dict(t_max=-12, t_min=-22, precip_prob=10, wind_ms=2),
    Condition.storm: dict(t_max=20, t_min=12, precip_prob=90, wind_ms=15, code=95),
}


def typical_day(condition: Condition) -> DayWeather:
    """A forecast day that classifies as `condition`, for override files and tests."""
    return DayWeather(source="forecast", condition=condition, **_TYPICAL[condition])


def typical_hour(condition: Condition, at: datetime) -> HourWeather:
    t = _TYPICAL[condition]
    return HourWeather(at=at, condition=condition, temp=t["t_max"], precip_prob=t["precip_prob"],
                       wind_ms=t["wind_ms"])
