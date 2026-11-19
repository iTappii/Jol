"""Adapting the plan to the weather (SSOT §5). Pure functions on plain data, like the generator.

The plan never changes by itself: this module only *finds* what is worth suggesting.

  * `swap_candidates`   tomorrow's Weather score fell by 0.3+ (or a storm is coming for a mountain
                        trip) -> which other day to trade places with
  * `needs_indoor`, `indoor_candidates`
                        rain now and the next point is outdoors -> indoor places within 20 minutes
  * `best_time`         the best day of the trip and the best hours of it for one place, by weather
                        and opening hours (crowds join in phase 5)
  * `safety_warnings`   what a tourist should know before going to the mountains

Services (app/services/adapt.py) load the rows, call these, verify the result with a trial re-plan
and store a proposal.
"""

import math
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from app.domain.trip.config import RouteConfig
from app.domain.trip.scoring import interest, rating_fit
from app.domain.trip.travel import haversine_km
from app.domain.trip.types import Condition, DayWeather, HourWeather, PlaceInfo, PlannedDay
from app.domain.trip.weather import condition_at, place_weather_score

# --- the day as the triggers see it --------------------------------------------------------------


@dataclass(frozen=True)
class DayView:
    day_id: int
    index: int
    date: date | None
    places: tuple[PlaceInfo, ...]  # everything planned that day, in order
    city: DayWeather
    cells: dict[str, DayWeather] = field(default_factory=dict)
    is_excursion: bool = False
    overnight: bool = False
    prev_overnight: bool = False
    started: bool = False  # something is already visited or skipped
    baseline: float | None = None  # the day's Weather score when the plan was last made / answered

    @property
    def sights(self) -> tuple[PlaceInfo, ...]:
        return tuple(p for p in self.places if not p.is_food)

    @property
    def movable(self) -> bool:
        return not (self.started or self.overnight or self.prev_overnight)


def point_weather(cfg: RouteConfig, place: PlaceInfo, day: DayView) -> DayWeather:
    return condition_at(place, day.city, day.cells, cfg)


def day_score(cfg: RouteConfig, content: DayView, under: DayView | None = None) -> float:
    """Mean Weather score of the points of `content`, as if the day had `under`'s weather (its own
    by default). Sights count; a day with nothing but meals is judged by those; an empty day has
    nothing to protect."""
    weather = under or content
    points = content.sights or content.places
    if not points:
        return 1.0
    scores = [
        place_weather_score(cfg, point_weather(cfg, p, weather).condition, p) for p in points
    ]
    return sum(scores) / len(scores)


def view_of_planned(day: PlannedDay, by_id: dict[int, PlaceInfo]) -> DayView:
    """A freshly planned day as the triggers see it (for the baseline score)."""
    return DayView(
        day_id=0, index=day.index, date=day.date,
        places=tuple(by_id[i.place_id] for i in day.items if i.place_id in by_id),
        city=day.weather, cells=day.cell_weather, is_excursion=day.is_excursion,
        overnight=day.overnight,
    )


def has_forecast(day: DayView) -> bool:
    return day.city.source == "forecast"


# --- trigger 1: tomorrow got worse -> trade days -------------------------------------------------


@dataclass(frozen=True)
class SwapChoice:
    day_id: int  # the day that got worse
    other_id: int  # the day it trades places with
    reason: str  # drop | storm
    score_now: float  # the worse day's Weather score on the new forecast
    score_before: float  # ...when the plan was made (baseline); equals score_now for a storm
    score_after: float  # ...after the swap, on the other day's weather
    gain: float  # average gain of the two days


def _excursion_place(day: DayView) -> PlaceInfo | None:
    return next((p for p in day.places if p.is_day_trip), None) if day.is_excursion else None


def _can_swap(a: DayView, b: DayView, last_index: int) -> bool:
    if not (a.movable and b.movable) or a.date is None or b.date is None:
        return False
    for src, dst in ((a, b), (b, a)):
        if src.is_excursion and dst.index in (0, last_index):
            return False
    return True


def _storm_ahead(cfg: RouteConfig, day: DayView, today: date) -> bool:
    place = _excursion_place(day)
    if place is None or day.date is None or not has_forecast(day):
        return False
    ahead = (day.date - today).days
    if not 0 < ahead <= cfg.adapt.storm_lookahead_days:
        return False
    return point_weather(cfg, place, day).condition is Condition.storm


def swap_candidates(
    cfg: RouteConfig,
    days: list[DayView],
    today: date,
    *,
    only: set[int] | None = None,
    exclude: dict[int, set[int]] | None = None,
) -> list[SwapChoice]:
    """The best swap for every day that triggers, best partner first. `only` limits the days
    looked at (by day id); `exclude[day id]` lists partners that were tried and did not fit."""
    last = max((d.index for d in days), default=0)
    floor = today  # a partner must be after today: today's plan is under way
    out: list[SwapChoice] = []
    for day in days:
        if only is not None and day.day_id not in only:
            continue
        if not day.movable or day.date is None or not has_forecast(day):
            continue
        now = day_score(cfg, day)
        storm = _storm_ahead(cfg, day, today)
        drop = None
        if day.date == today + timedelta(days=1) and day.baseline is not None:
            drop = day.baseline - now
        if not storm and (drop is None or drop < cfg.adapt.swap_drop - 1e-9):
            continue
        best: SwapChoice | None = None
        best_key: tuple[float, int, int] | None = None
        for other in days:
            if other is day or other.date is None or other.date <= floor:
                continue
            if other.day_id in (exclude or {}).get(day.day_id, ()):
                continue
            if not has_forecast(other) or not _can_swap(day, other, last):
                continue
            after_day = day_score(cfg, day, other)
            after_other = day_score(cfg, other, day)
            before = now + day_score(cfg, other)
            gain = (after_day + after_other - before) / 2
            if gain < cfg.adapt.swap_min_gain:
                continue
            place = _excursion_place(day)
            if place is not None and point_weather(cfg, place, other).condition is Condition.storm:
                continue
            key = (round(gain, 6), -abs(other.index - day.index), -other.index)
            if best_key is None or key > best_key:
                best_key = key
                best = SwapChoice(
                    day.day_id, other.day_id, "storm" if storm else "drop", now,
                    day.baseline if drop is not None else now, after_day, gain,
                )
        if best is not None:
            out.append(best)
    return out


def storm_excursions(cfg: RouteConfig, days: list[DayView], today: date) -> list[DayView]:
    """Mountain-trip days with a storm coming (within the look-ahead), not yet under way."""
    return [d for d in days if d.movable and _storm_ahead(cfg, d, today)]


# --- trigger 2: rain now, next point outdoors -> an indoor place close by ------------------------


def needs_indoor(condition: Condition, place: PlaceInfo) -> bool:
    return condition in (Condition.rain, Condition.storm) and place.weather_type == "outdoor"


def rain_radius_km(cfg: RouteConfig) -> float:
    """Distance that is `rain_now_minutes` away by taxi, the way the generator estimates it."""
    t = cfg.travel
    minutes = cfg.adapt.rain_now_minutes - t.overhead_min["taxi"]
    return max(0.5, minutes / 60 * t.speeds_kmh["taxi"] / t.detour_factor)


def _open_for(place: PlaceInfo, when: datetime, need_min: int) -> bool:
    if place.hours is None:
        return True
    minute = when.hour * 60 + when.minute
    for i in place.hours[when.weekday()]:
        if i.start <= minute and minute + need_min <= i.end:
            return True
    return any(
        i.end > 1440 and minute + 1440 + need_min <= i.end
        for i in place.hours[(when.weekday() - 1) % 7]
    )


def indoor_candidates(
    cfg: RouteConfig,
    target: PlaceInfo,
    places: list[PlaceInfo],
    used: set[int],
    when: datetime,
    *,
    styles: frozenset[str] = frozenset(),
    limit: int | None = None,
) -> list[PlaceInfo]:
    """Indoor places of the same kind within `rain_now_minutes` of `target`, open now, best
    first. The service verifies each with a trial re-plan of the day."""
    radius = rain_radius_km(cfg)
    wants_food = target.is_food
    found = []
    for p in places:
        if (
            p.id == target.id or p.id in used or p.weather_type != "indoor"
            or p.is_day_trip or p.is_food != wants_food
        ):
            continue
        d = haversine_km(p.point, target.point)
        if d > radius or not _open_for(p, when, min(p.visit_min or 60, 45)):
            continue
        closeness = 1 - d / radius
        found.append((0.4 * interest(cfg, p, styles) + 0.3 * rating_fit(cfg, p)
                      + 0.3 * closeness, -p.id, p))
    found.sort(key=lambda t: (t[0], t[1]), reverse=True)
    ranked = [p for _, _, p in found]
    return ranked[: limit or cfg.adapt.rain_candidates]


# --- safety in the mountains ---------------------------------------------------------------------


def is_mountain(cfg: RouteConfig, place: PlaceInfo) -> bool:
    high = place.altitude_m is not None and place.altitude_m >= cfg.adapt.mountain_altitude_m
    return high or "mountains" in place.tags


def safety_warnings(cfg: RouteConfig, place: PlaceInfo, weather: DayWeather) -> list[str]:
    """Codes the app turns into text: storm | wind | cold | wet."""
    if not is_mountain(cfg, place):
        return []
    out = []
    a = cfg.adapt
    if weather.condition is Condition.storm:
        out.append("storm")
    if weather.wind_ms is not None and weather.wind_ms >= a.safety_wind_ms:
        out.append("wind")
    if weather.t_min is not None and weather.t_min <= a.safety_cold_c:
        out.append("cold")
    if weather.condition is Condition.rain:
        out.append("wet")
    return out


# --- "best time to visit": the weather part ------------------------------------------------------


@dataclass(frozen=True)
class BestDay:
    date: date
    index: int | None  # day of the trip, when the date belongs to one
    condition: Condition
    score: float
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class BestHours:
    start_min: int
    end_min: int
    source: str  # hourly: from the hourly forecast | estimate: from the day's forecast only


@dataclass(frozen=True)
class BestTime:
    days: tuple[BestDay, ...]  # every candidate day the place is open
    best: BestDay | None
    hours: BestHours | None


def _spans(cfg: RouteConfig, place: PlaceInfo, weekday: int) -> list[tuple[int, int]]:
    """Opening spans of that weekday clipped to the hours a tourist is out (08:00-21:00)."""
    lo, hi = cfg.adapt.day_hours
    if place.hours is None:
        return [(lo, hi)]
    out = []
    for i in place.hours[weekday]:
        a, b = max(i.start, lo), min(i.end, hi)
        if b > a:
            out.append((a, b))
    return out


def best_time(
    cfg: RouteConfig,
    place: PlaceInfo,
    days: list[tuple[date, int | None, DayWeather]],
    hourly: list[HourWeather] | None = None,
) -> BestTime:
    """`days`: the candidate dates with the place's own weather for each (the trip's days, or the
    next week). Closed days are skipped. Ties go to the earlier day."""
    scored: list[BestDay] = []
    for d, index, weather in days:
        if not _spans(cfg, place, d.weekday()):
            continue
        scored.append(BestDay(
            d, index, weather.condition,
            place_weather_score(cfg, weather.condition, place),
            tuple(safety_warnings(cfg, place, weather)),
        ))
    if not scored:
        return BestTime((), None, None)
    best = max(scored, key=lambda s: (s.score, -s.date.toordinal()))
    weather = next(w for d, _, w in days if d == best.date)
    return BestTime(tuple(scored), best, _best_hours(cfg, place, best.date, weather, hourly or []))


def _best_hours(
    cfg: RouteConfig, place: PlaceInfo, day: date, weather: DayWeather, hourly: list[HourWeather]
) -> BestHours | None:
    spans = _spans(cfg, place, day.weekday())
    if not spans:
        return None
    visit = place.visit_min or (
        cfg.day.default_excursion_visit_min if place.is_day_trip else cfg.day.default_visit_min
    )
    length = max(1, min(4, math.ceil(visit / 60)))
    by_hour = {h.at.hour: h for h in hourly if h.at.date() == day}
    best: tuple[float, int] | None = None
    for a, b in spans:
        first = math.ceil(a / 60)
        for start in range(first, b // 60 - length + 1):
            hours = [by_hour.get(start + k) for k in range(length)]
            if any(h is None for h in hours):
                continue
            avg = sum(place_weather_score(cfg, h.condition, place) for h in hours if h) / length
            if best is None or avg > best[0] + 1e-9:
                best = (avg, start)
    if best is not None:
        return BestHours(best[1] * 60, (best[1] + length) * 60, "hourly")
    # no hourly data for that day: estimate from the day's forecast
    windows = [cfg.adapt.heat_morning, cfg.adapt.heat_evening] if (
        weather.condition is Condition.heat) else []
    for lo, hi in windows:
        for a, b in spans:
            s, e = max(a, lo), min(b, hi)
            if e - s >= min(visit, 60):
                return BestHours(s, e, "estimate")
    a, b = spans[0]
    return BestHours(a, b, "estimate")
