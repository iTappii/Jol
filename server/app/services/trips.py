"""From a tourist's answers to a stored trip: build the generator input, run it, save the result."""

import logging
import time
from dataclasses import dataclass
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.schemas_trip import TripRequest
from app.core.config import Settings
from app.core.tokens import hash_token, new_secret_token
from app.domain.hours import ALMATY, try_parse
from app.domain.trip.adapt import day_score, view_of_planned
from app.domain.trip.budget import nights_of, resolve_budget
from app.domain.trip.config import RouteConfig
from app.domain.trip.planner import generate_plan
from app.domain.trip.travel import RoadMetrics
from app.domain.trip.types import (
    DayWeather,
    PlaceInfo,
    PlanResult,
    Point,
    StayInfo,
    TripInput,
    Warning,
)
from app.domain.trip.weather import (
    city_cell,
    day_weather_to_dict,
    place_cell,
    weather_for_days,
)
from app.models import DayPlan, Dish, Place, PlanItem, Stay, Trip, TripWish, User
from app.models.enums import (
    Currency,
    LodgingMode,
    StaySource,
    WishKind,
    WishStatus,
)
from app.services.geocode import Geocoder
from app.services.open_meteo import WeatherProvider

log = logging.getLogger("jol.trips")

GENERATOR_VERSION = "1"


class TripInputError(ValueError):
    """The request cannot be turned into a trip (maps to 422)."""


@dataclass
class GenerationDeps:
    settings: Settings
    cfg: RouteConfig
    weather: WeatherProvider
    geocoder: Geocoder
    metrics: RoadMetrics | None = None


def to_place_info(p: Place) -> PlaceInfo:
    return PlaceInfo(
        id=p.id, name_en=p.name_en, name_ru=p.name_ru, point=Point(p.lat, p.lon),
        category=p.category.value, weather_type=p.weather_type.value,
        segment=p.segment.value if p.segment else None, tags=frozenset(p.tags or []),
        avg_check_kzt=p.avg_check_kzt, entry_price_kzt=p.entry_price_kzt,
        hours=try_parse(p.opening_hours), visit_min=p.visit_duration_min, rating=p.rating,
        is_day_trip=p.is_day_trip, dish_ids=frozenset(d.id for d in p.dishes),
        altitude_m=p.altitude_m,
    )


def kzt(amount: int | None, currency: Currency, settings: Settings) -> int | None:
    if amount is None:
        return None
    rate = {
        Currency.KZT: 1.0, Currency.USD: settings.kzt_per_usd, Currency.EUR: settings.kzt_per_eur,
        Currency.RUB: settings.kzt_per_rub,
    }[currency]
    return round(amount * rate)


def almaty_today() -> date:
    return datetime.now(ALMATY).date()


def _parse_start(raw: str | None, today: date) -> date | None:
    if not raw:
        return None
    try:
        start = date.fromisoformat(raw)
    except ValueError as exc:
        raise TripInputError("start_date must look like 2026-06-02") from exc
    if (today - start).days > 1:
        raise TripInputError("start_date is in the past")
    return start


def _stays(req: TripRequest, deps: GenerationDeps, days: int, warnings: list[Warning]
           ) -> list[tuple[StayInfo, dict]]:
    """Lodging rows as (planner stay, columns for the Stay table)."""
    if req.lodging_mode is LodgingMode.ignore or not req.stays:
        return []
    nights = nights_of(days)
    center = Point(*deps.cfg.day.center)
    out: list[tuple[StayInfo, dict]] = []
    stays = req.stays if req.lodging_mode is LodgingMode.booked else req.stays[:1]
    for s in stays:
        price = kzt(s.price_per_night, req.currency, deps.settings) or 0
        point, geocoded, address = None, False, (s.address or "").strip() or None
        if req.lodging_mode is LodgingMode.booked:
            is_link = bool(address) and address.lower().startswith(("http://", "https://"))
            if s.lat is not None and s.lon is not None:
                point = Point(s.lat, s.lon)
            elif is_link:
                warnings.append(Warning("links_not_supported"))
            elif address:
                point = deps.geocoder.locate(address)
                geocoded = point is not None
                if point is None:
                    warnings.append(Warning("stay_not_found"))
            else:
                warnings.append(Warning("stay_not_found"))
        first = min(s.first_night, max(nights - 1, 0))
        last = s.last_night if s.last_night is None else max(min(s.last_night, nights - 1), first)
        info = StayInfo(point or center, price, first, last, ref=len(out))
        out.append((info, {
            "address": address, "lat": point.lat if point else None,
            "lon": point.lon if point else None, "geocoded": geocoded,
            "first_night": first, "last_night": last, "price_per_night_kzt": price,
            "source": StaySource.own,
        }))
    return out


def create_trip(
    db: Session, req: TripRequest, user: User | None, deps: GenerationDeps,
    *, today: date | None = None,
) -> tuple[Trip, str | None]:
    """Generates and stores a trip. Returns it with the claim token when it is anonymous."""
    started = time.perf_counter()
    cfg, settings = deps.cfg, deps.settings
    today = today or almaty_today()
    start = _parse_start(req.start_date, today)
    warnings: list[Warning] = []

    top = req.top_route
    place_ids = [] if top else list(dict.fromkeys(req.place_ids))
    dish_ids = [] if top else list(dict.fromkeys(req.dish_ids))
    styles = [] if top else [s.value for s in req.styles]
    quiet = False if top else (req.quiet or "quiet" in styles)
    lodging_mode = LodgingMode.ignore if top else req.lodging_mode

    stay_rows = [] if top else _stays(req, deps, req.days, warnings)
    stays = [s for s, _ in stay_rows]
    amount = kzt(req.budget.amount, req.currency, settings)
    budget = resolve_budget(
        days=req.days, amount_kzt=amount, per=req.budget.per.value,
        includes_lodging=req.budget.includes_lodging, stays=stays,
        explicit_segment=req.budget.segment.value if req.budget.segment else None,
    )
    if budget.lodging_exceeds_budget:
        warnings.append(Warning("lodging_exceeds_budget"))

    published = list(db.scalars(
        select(Place).where(Place.is_published.is_(True)).options(selectinload(Place.dishes))
    ))
    pool = {p.id for p in published}
    known_dishes = set(db.scalars(select(Dish.id).where(Dish.id.in_(dish_ids))))
    place_ids = [i for i in place_ids if i in pool]
    dish_ids = [i for i in dish_ids if i in known_dishes]

    forecast, ok = deps.weather.forecast(start, req.days, today)
    if not ok:
        warnings.append(Warning("forecast_unavailable"))
    weather = weather_for_days(cfg, start, req.days, forecast, today)
    infos = [to_place_info(p) for p in published]
    cell_weather = _cell_weather(deps, infos, start, req.days, weather, today, warnings)

    trip_input = TripInput(
        days=req.days, start_date=start, segment=budget.segment, styles=frozenset(styles),
        pace=req.pace.value, transport=req.transport.value, quiet=quiet,
        wish_place_ids=place_ids, wish_dish_ids=dish_ids, stays=stays,
        daily_budget_kzt=budget.daily_spend_kzt,
    )
    plan = generate_plan(
        trip_input, infos, weather, cfg, metrics=deps.metrics, solver=settings.route_solver,
        cell_weather=cell_weather,
    )
    warnings = [*warnings, *plan.warnings]

    trip = Trip(
        user_id=user.id if user else None, start_date=start, days=req.days,
        currency=req.currency, budget_amount=req.budget.amount, budget_scope=req.budget.per,
        budget_includes_lodging=req.budget.includes_lodging,
        budget_total_kzt=budget.total_kzt, daily_budget_kzt=budget.daily_spend_kzt,
        segment=budget.segment, lodging_mode=lodging_mode, styles=styles, pace=req.pace,
        transport=req.transport, quiet_mode=quiet, is_top_route=top, language=req.language,
        warnings=[{"code": w.code, "params": w.params} for w in warnings],
        generator_version=GENERATOR_VERSION,
        saved_at=None,
    )
    token = None
    if user is None:
        token = new_secret_token()
        trip.claim_token_hash = hash_token(token)
    else:
        trip.saved_at = datetime.now(UTC)
    db.add(trip)
    db.flush()
    _persist(db, trip, plan, stay_rows, place_ids, dish_ids, {p.id: p for p in infos}, cfg)
    trip.generation_ms = round((time.perf_counter() - started) * 1000)
    db.commit()
    log.info("trip %s: %d days, %d wishes, %d ms", trip.id, req.days,
             len(place_ids) + len(dish_ids), trip.generation_ms)
    return trip, token


def _cell_weather(
    deps: GenerationDeps, places: list[PlaceInfo], start: date | None, days: int,
    city: list[DayWeather], today: date, warnings: list[Warning],
) -> dict[str, list[DayWeather]]:
    """The forecast of every cell other than the city's (mountains, Charyn, Kolsai), per day. A day
    the forecast does not reach gets the city's weather for it. Nothing to ask without dates."""
    if start is None:
        return {}
    cfg = deps.cfg
    home = city_cell(cfg).key
    cells = {c.key: c for c in (place_cell(cfg, p) for p in places) if c.key != home}
    if not cells:
        return {}
    data, ok = deps.weather.daily_cells(list(cells.values()), today)
    if not ok and not any(w.code == "forecast_unavailable" for w in warnings):
        warnings.append(Warning("forecast_unavailable"))
    out: dict[str, list[DayWeather]] = {}
    for key, by_date in data.items():
        if not by_date:
            continue
        out[key] = [
            by_date.get(date.fromordinal(start.toordinal() + i)) or city[i] for i in range(days)
        ]
    return out


def _persist(db: Session, trip: Trip, plan: PlanResult, stay_rows: list[tuple[StayInfo, dict]],
             place_ids: list[int], dish_ids: list[int], by_id: dict[int, PlaceInfo],
             cfg: RouteConfig) -> None:
    stay_ids: dict[int, int] = {}
    for info, cols in stay_rows:
        stay = Stay(trip_id=trip.id, **cols)
        db.add(stay)
        db.flush()
        stay_ids[info.ref] = stay.id

    reasons = {(u.kind, u.ref_id): u.reason for u in plan.unplaced}
    for pid in place_ids:
        planned = pid in plan.fulfilled_places
        db.add(TripWish(
            trip_id=trip.id, kind=WishKind.place, place_id=pid,
            status=WishStatus.planned if planned else WishStatus.unplaced,
            unplaced_reason=None if planned else reasons.get(("place", pid), "no_time"),
        ))
    for did in dish_ids:
        planned = did in plan.fulfilled_dishes
        db.add(TripWish(
            trip_id=trip.id, kind=WishKind.dish, dish_id=did,
            status=WishStatus.planned if planned else WishStatus.unplaced,
            unplaced_reason=None if planned else reasons.get(("dish", did), "no_time"),
        ))

    for day in plan.days:
        leg = day.depart_leg
        row = DayPlan(
            trip_id=trip.id, day_index=day.index, date=day.date,
            stay_id=stay_ids.get(day.stay_ref) if day.stay_ref is not None else None,
            segment=day.segment, theme=day.theme, is_excursion=day.is_excursion,
            overnight=day.overnight,
            weather={
                "source": day.weather.source, "condition": day.weather.condition.value,
                "t_max": day.weather.t_max, "t_min": day.weather.t_min,
                "precip_prob": day.weather.precip_prob, "wind_ms": day.weather.wind_ms,
            },
            cell_weather={k: day_weather_to_dict(v) for k, v in day.cell_weather.items()},
            weather_score=day_score(cfg, view_of_planned(day, by_id)),
            weather_checked_at=datetime.now(UTC),
            base_lat=day.base.lat, base_lon=day.base.lon,
            entry_kzt=day.entry_kzt, food_kzt=day.food_kzt, transport_kzt=day.transport_kzt,
            lodging_kzt=day.lodging_kzt,
            depart_mode=leg.mode.value if leg else None,
            depart_minutes=leg.minutes if leg else None,
            depart_distance_m=leg.distance_m if leg else None,
            depart_cost_kzt=leg.cost_kzt if leg else None,
        )
        for pos, item in enumerate(day.items):
            nxt = item.leg_to_next
            row.items.append(PlanItem(
                position=pos, place_id=item.place_id, kind=item.kind, meal=item.meal,
                start_minute=item.start_min, duration_min=item.duration_min,
                is_mandatory=item.mandatory, cost_kzt=item.cost_kzt,
                reason_code=item.reason.code, reason_params=dict(item.reason.params),
                alternatives=[
                    {"segment": a.segment, "place_id": a.place_id, "cost_kzt": a.cost_kzt}
                    for a in item.alternatives
                ],
                next_mode=nxt.mode.value if nxt else None,
                next_minutes=nxt.minutes if nxt else None,
                next_distance_m=nxt.distance_m if nxt else None,
                next_cost_kzt=nxt.cost_kzt if nxt else None,
            ))
        trip.day_plans.append(row)
    db.flush()


def load_trip(db: Session, trip_id) -> Trip | None:  # noqa: ANN001
    return db.scalar(
        select(Trip).where(Trip.id == trip_id).options(
            selectinload(Trip.wishes), selectinload(Trip.stays),
            selectinload(Trip.day_plans).selectinload(DayPlan.items),
        )
    )

