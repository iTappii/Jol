"""Database rows -> trip wire format, with texts in the trip language."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.schemas_trip import (
    AlternativeOut,
    BudgetSummary,
    DayPlanOut,
    LegOut,
    PlanItemOut,
    StayOut,
    TripDetail,
    TripWarning,
    WeatherOut,
    WishOut,
)
from app.api.serializers import dish_summary, now_almaty, place_summary
from app.domain.trip.explain import (
    TemplateExplainer,
    theme_label,
    unplaced_text,
    warning_text,
)
from app.domain.trip.types import Reason
from app.models import DayPlan, Dish, Place, PlanItem, Trip
from app.models.enums import Language

_explainer = TemplateExplainer()


def _leg(mode, minutes, distance_m, cost) -> LegOut | None:  # noqa: ANN001
    if mode is None:
        return None
    return LegOut(mode=mode, minutes=minutes or 0, distance_m=distance_m or 0, cost_kzt=cost or 0)


def trip_detail(db: Session, trip: Trip, *, claim_token: str | None = None) -> TripDetail:
    lang = trip.language
    now = now_almaty()

    place_ids = {i.place_id for d in trip.day_plans for i in d.items}
    place_ids |= {w.place_id for w in trip.wishes if w.place_id}
    place_ids |= {a["place_id"] for d in trip.day_plans for i in d.items for a in i.alternatives}
    places = {
        p.id: p for p in db.scalars(select(Place).where(Place.id.in_(place_ids)))
    } if place_ids else {}
    dish_ids = {w.dish_id for w in trip.wishes if w.dish_id}
    dishes = {
        d.id: d for d in db.scalars(select(Dish).where(Dish.id.in_(dish_ids)))
    } if dish_ids else {}

    days = [_day(d, places, dishes, lang, now) for d in trip.day_plans]
    spend = sum(d.spend_kzt for d in days)
    lodging = sum(d.lodging_kzt for d in days)
    over = None
    if trip.daily_budget_kzt:
        allowed = trip.daily_budget_kzt * trip.days
        if spend > allowed:
            over = round((spend - allowed) / allowed * 100)

    return TripDetail(
        id=str(trip.id), created_at=trip.created_at, saved=trip.user_id is not None,
        start_date=trip.start_date.isoformat() if trip.start_date else None,
        days_count=trip.days, language=lang, currency=trip.currency, pace=trip.pace,
        transport=trip.transport, quiet=trip.quiet_mode, is_top_route=trip.is_top_route,
        styles=list(trip.styles or []), lodging_mode=trip.lodging_mode,
        stays=[
            StayOut(id=s.id, address=s.address, lat=s.lat, lon=s.lon, first_night=s.first_night,
                    last_night=s.last_night, price_per_night_kzt=s.price_per_night_kzt,
                    source=s.source)
            for s in trip.stays
        ],
        wishes=[_wish(w, places, dishes, lang, now) for w in trip.wishes],
        days=days,
        budget=BudgetSummary(
            segment=trip.segment, currency=trip.currency, budget_total_kzt=trip.budget_total_kzt,
            daily_budget_kzt=trip.daily_budget_kzt, planned_spend_kzt=spend,
            planned_lodging_kzt=lodging, planned_total_kzt=spend + lodging, over_budget_pct=over,
        ),
        warnings=[
            TripWarning(code=w["code"], day=(w.get("params") or {}).get("day"),
                        message=warning_text(w["code"], w.get("params") or {}, lang.value))
            for w in trip.warnings or []
        ],
        claim_token=claim_token,
    )


def _wish(w, places: dict[int, Place], dishes: dict[int, Dish], lang: Language, now) -> WishOut:  # noqa: ANN001
    place = places.get(w.place_id) if w.place_id else None
    dish = dishes.get(w.dish_id) if w.dish_id else None
    return WishOut(
        id=w.id, kind=w.kind, status=w.status, unplaced_reason=w.unplaced_reason,
        reason_text=unplaced_text(w.unplaced_reason, lang.value) if w.unplaced_reason else None,
        place=place_summary(place, lang, now) if place else None,
        dish=dish_summary(dish, lang) if dish else None,
    )


def _day(d: DayPlan, places: dict[int, Place], dishes: dict[int, Dish], lang: Language, now
         ) -> DayPlanOut:  # noqa: ANN001
    spend = d.entry_kzt + d.food_kzt + d.transport_kzt
    return DayPlanOut(
        id=d.id, index=d.day_index, date=d.date.isoformat() if d.date else None,
        version=d.version, segment=d.segment, theme=d.theme,
        theme_label=theme_label(d.theme, lang.value), is_excursion=d.is_excursion,
        overnight=d.overnight, weather=WeatherOut(**d.weather) if d.weather else WeatherOut(
            source="climate", condition="clear"),
        base_lat=d.base_lat, base_lon=d.base_lon, stay_id=d.stay_id, day_mode=d.day_mode,
        entry_kzt=d.entry_kzt, food_kzt=d.food_kzt, transport_kzt=d.transport_kzt,
        lodging_kzt=d.lodging_kzt, spend_kzt=spend, total_kzt=spend + d.lodging_kzt,
        depart_leg=_leg(d.depart_mode, d.depart_minutes, d.depart_distance_m, d.depart_cost_kzt),
        items=[_item(i, places, dishes, lang, now) for i in d.items],
    )


def _item(i: PlanItem, places: dict[int, Place], dishes: dict[int, Dish], lang: Language, now
          ) -> PlanItemOut:  # noqa: ANN001
    place = places[i.place_id]
    dish_names = {k: v.name(lang) for k, v in dishes.items()}
    dish_id = (i.reason_params or {}).get("dish_id")
    if dish_id and dish_id not in dish_names:
        dish = next((x for x in place.dishes if x.id == dish_id), None)
        if dish:
            dish_names[dish_id] = dish.name(lang)
    reason = Reason(i.reason_code, dict(i.reason_params or {}))
    return PlanItemOut(
        id=i.id, position=i.position, kind=i.kind, meal=i.meal, start_minute=i.start_minute,
        duration_min=i.duration_min, is_mandatory=i.is_mandatory, cost_kzt=i.cost_kzt,
        status=i.status, reason=_explainer.explain(reason, lang.value, dish_names=dish_names),
        reason_code=i.reason_code, place=place_summary(place, lang, now),
        leg_to_next=_leg(i.next_mode, i.next_minutes, i.next_distance_m, i.next_cost_kzt),
        alternatives=[
            AlternativeOut(segment=a["segment"], place_id=a["place_id"],
                           name=places[a["place_id"]].name(lang), cost_kzt=a["cost_kzt"])
            for a in i.alternatives if a["place_id"] in places
        ],
    )

