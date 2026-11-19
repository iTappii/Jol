"""Applying the tourist's edits to a stored plan (phase 3).

The rules of an edit live in `app/domain/trip/dayedit.py` and work on plain data. This module is
the thin layer around them: lock the trip, check the versions the app edited against, turn rows
into `DayState`s, run the edit, store what came out, and keep the rest of the trip consistent
(wishes, budget warnings).

* One batch is all or nothing: any refused operation rolls the whole batch back.
* `client_id` makes a retry harmless (see `PlanEdit`).
* A day's `version` goes up on every plan-changing edit, not on visited / skipped marks. A batch
  that changes a day must name the version it was made on; if the day has moved on, nothing is
  applied (`VersionConflict`). Marks never conflict: they commute with everything.
"""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.schemas_trip import EditBatch
from app.core.config import Settings
from app.domain.trip.adapt import day_score, view_of_planned
from app.domain.trip.budget import nights_of, stay_for_night
from app.domain.trip.config import RouteConfig
from app.domain.trip.dayedit import (
    DayState,
    EditContext,
    EditError,
    ItemState,
    Op,
    apply_op,
    replacement_candidates,
    replan,
)
from app.domain.trip.planner import budget_warnings
from app.domain.trip.travel import RoadMetrics, haversine_km
from app.domain.trip.types import (
    Condition,
    DayWeather,
    Mode,
    PlaceInfo,
    PlannedDay,
    Point,
    Reason,
    StayInfo,
    TripInput,
)
from app.domain.trip.weather import day_weather_from_dict
from app.models import DayPlan, Place, PlanEdit, PlanItem, Trip
from app.models.enums import (
    BudgetSegment,
    ItemKind,
    ItemStatus,
    TravelMode,
    WishKind,
    WishStatus,
)
from app.services.trips import load_trip, to_place_info

log = logging.getLogger("jol.plan_edit")


class VersionConflict(Exception):
    """The plan changed after the app last saw it (HTTP 409)."""


class EditRejected(Exception):
    """An operation is not allowed or does not fit (HTTP 422). `code` keys the message."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass
class EditDeps:
    settings: Settings
    cfg: RouteConfig
    metrics: RoadMetrics | None = None


# --- rows -> domain ----------------------------------------------------------------------------


def _weather(d: DayPlan) -> DayWeather:
    w = d.weather or {}
    return DayWeather(
        source=w.get("source", "climate"), condition=Condition(w.get("condition", "clear")),
        t_max=w.get("t_max"), t_min=w.get("t_min"), precip_prob=w.get("precip_prob"),
        wind_ms=w.get("wind_ms"),
    )


day_weather = _weather  # public name for the weather proposals


def day_states(trip: Trip) -> dict[int, DayState]:
    """Every day of the trip as a `DayState`, keyed by the day's row id."""
    out: dict[int, DayState] = {}
    prev_overnight = False
    for d in trip.day_plans:
        items = [
            ItemState(
                place_id=i.place_id, kind=i.kind.value, meal=i.meal, mandatory=i.is_mandatory,
                reason=Reason(i.reason_code, dict(i.reason_params or {})),
                status=i.status.value, start_min=i.start_minute, duration_min=i.duration_min,
                cost_kzt=i.cost_kzt, alternatives=list(i.alternatives or []), item_id=i.id,
            )
            for i in d.items
        ]
        out[d.id] = DayState(
            day_id=d.id, index=d.day_index, date=d.date, weather=_weather(d),
            base=Point(d.base_lat, d.base_lon), stay_ref=d.stay_id, segment=d.segment.value,
            is_excursion=d.is_excursion, overnight=d.overnight, prev_overnight=prev_overnight,
            items=items, day_mode=Mode(d.day_mode.value) if d.day_mode else None,
            leg_modes={k: Mode(v) for k, v in (d.leg_modes or {}).items()},
            cell_weather={k: day_weather_from_dict(v) for k, v in (d.cell_weather or {}).items()},
        )
        prev_overnight = d.overnight
    return out


def trip_input(trip: Trip) -> TripInput:
    """The tourist's preferences; each day brings its own segment, weather and base."""
    return TripInput(
        days=1, start_date=None, segment=trip.segment.value,
        styles=frozenset(trip.styles or []), pace=trip.pace.value,
        transport=trip.transport.value, quiet=trip.quiet_mode,
        daily_budget_kzt=trip.daily_budget_kzt,
    )


def load_places(db: Session, trip: Trip) -> tuple[list[PlaceInfo], dict[int, PlaceInfo]]:
    """Published places (what a rebuild may pick from) and, on top, the places the plan already
    refers to even if they were unpublished since."""
    published = [
        to_place_info(p) for p in db.scalars(
            select(Place).where(Place.is_published.is_(True)).options(selectinload(Place.dishes))
        )
    ]
    by_id = {p.id: p for p in published}
    missing = {i.place_id for d in trip.day_plans for i in d.items} - set(by_id)
    if missing:
        for p in db.scalars(
            select(Place).where(Place.id.in_(missing)).options(selectinload(Place.dishes))
        ):
            by_id[p.id] = to_place_info(p)
    return published, by_id


def item_cost(place: PlaceInfo, kind: str, segment: str, cfg: RouteConfig) -> int:
    if kind == "meal":
        if place.avg_check_kzt is not None:
            return place.avg_check_kzt
        return cfg.food.default_check_kzt[segment]
    return place.entry_price_kzt or 0


# --- applying a batch --------------------------------------------------------------------------


def apply_edits(db: Session, trip: Trip, batch: EditBatch, deps: EditDeps) -> Trip:
    """Applies `batch` and commits. Returns the trip as it is afterwards."""
    # serialise edits of one trip: the version check below is only meaningful under the lock
    db.execute(select(Trip.id).where(Trip.id == trip.id).with_for_update())
    db.expire_all()
    fresh = load_trip(db, trip.id)
    assert fresh is not None
    trip = fresh

    seen = db.scalar(
        select(PlanEdit.id).where(
            PlanEdit.trip_id == trip.id, PlanEdit.client_id == batch.client_id
        )
    )
    if seen is not None:  # a retry of a batch that went through
        return trip

    ops = [
        Op(
            op=o.op.value, day_id=o.day_id, item_id=o.item_id, place_id=o.place_id,
            to_day_id=o.to_day_id, mode=Mode(o.mode.value) if o.mode else None,
            segment=o.segment.value if o.segment else None,
            status=o.status.value if o.status else None,
        )
        for o in batch.ops
    ]
    _check_versions(trip, ops, {v.day_id: v.version for v in batch.base_versions})

    days = day_states(trip)
    published, by_id = load_places(db, trip)
    used = {i.place_id for s in days.values() for i in s.items}
    ctx = EditContext(deps.cfg, by_id, used)
    try:
        for op in ops:
            apply_op(days, op, ctx)
        planned = _replan_dirty(trip, days, published, ctx, deps)
    except EditError as exc:  # nothing has been written yet
        raise EditRejected(exc.code) from exc

    _store(trip, days, planned, deps.cfg, by_id)
    _sync_wishes(trip, by_id)
    _refresh_budget_warnings(trip, deps.cfg)
    db.add(PlanEdit(trip_id=trip.id, client_id=batch.client_id))
    db.commit()
    changed = sum(1 for s in days.values() if s.structural)
    log.info("trip %s: %d ops, %d days re-planned", trip.id, len(ops), changed)
    fresh = load_trip(db, trip.id)
    assert fresh is not None
    return fresh


def _check_versions(trip: Trip, ops: list[Op], versions: dict[int, int]) -> None:
    rows = {d.id: d for d in trip.day_plans}
    touched: set[int] = set()
    for op in ops:
        if op.op == "set_status":
            continue
        touched.add(op.day_id)
        if op.to_day_id is not None:
            touched.add(op.to_day_id)
    for day_id in touched:
        row = rows.get(day_id)
        if row is None:
            raise EditRejected("not_found")
        if day_id not in versions:
            raise EditRejected("bad_request")
        if versions[day_id] != row.version:
            raise VersionConflict


def _replan_dirty(
    trip: Trip, days: dict[int, DayState], published: list[PlaceInfo], ctx: EditContext,
    deps: EditDeps,
) -> dict[int, PlannedDay]:
    prefs = trip_input(trip)
    out: dict[int, PlannedDay] = {}
    for state in days.values():
        if not state.structural:
            continue
        elsewhere = {i.place_id for k, o in days.items() if k != state.day_id for i in o.items}
        planned = replan(
            state, prefs, published, ctx, used_elsewhere=elsewhere, metrics=deps.metrics,
            solver=deps.settings.route_solver,
        )
        out[state.day_id] = planned
        _adopt(state, planned)  # so that the next day's re-plan sees what this one picked
    return out


def _adopt(state: DayState, planned: PlannedDay) -> None:
    """The state after planning: same points (new ones from a rebuild included), planned order."""
    before = {i.place_id: i for i in state.items}
    items: list[ItemState] = []
    for it in planned.items:
        old = before.get(it.place_id)
        items.append(ItemState(
            place_id=it.place_id, kind=it.kind, meal=it.meal,
            mandatory=old.mandatory if old else it.mandatory,
            reason=old.reason if old else it.reason, status=old.status if old else "planned",
            start_min=it.start_min, duration_min=it.duration_min, cost_kzt=it.cost_kzt,
            alternatives=[
                {"segment": a.segment, "place_id": a.place_id, "cost_kzt": a.cost_kzt}
                for a in it.alternatives
            ],
            item_id=old.item_id if old else None,
        ))
    state.items = items
    state.is_excursion, state.overnight = planned.is_excursion, planned.overnight
    state.segment = planned.segment


# --- states -> rows ----------------------------------------------------------------------------


def _stay_infos(trip: Trip) -> list[StayInfo]:
    return [
        StayInfo(Point(s.lat or 0.0, s.lon or 0.0), s.price_per_night_kzt, s.first_night,
                 s.last_night, ref=s.id)
        for s in trip.stays
    ]


def _store(
    trip: Trip, days: dict[int, DayState], planned: dict[int, PlannedDay], cfg: RouteConfig,
    by_id: dict[int, PlaceInfo],
) -> None:
    now = datetime.now(UTC)
    rows = {d.id: d for d in trip.day_plans}
    items_by_id: dict[int, PlanItem] = {i.id: i for d in trip.day_plans for i in d.items}
    stays = _stay_infos(trip)

    # visited / skipped marks first: they are the only change to days that are not re-planned
    for state in days.values():
        for item in state.items:
            row = items_by_id.get(item.item_id) if item.item_id is not None else None
            if row is None:
                continue
            status = ItemStatus(item.status)
            if row.status != status:
                row.status = status
                row.visited_at = now if status is ItemStatus.visited else None

    for day_id, plan in planned.items():
        row, state = rows[day_id], days[day_id]
        row.segment = BudgetSegment(plan.segment)
        row.theme = plan.theme
        row.is_excursion, row.overnight = plan.is_excursion, plan.overnight
        row.entry_kzt, row.food_kzt = plan.entry_kzt, plan.food_kzt
        row.transport_kzt = plan.transport_kzt
        row.lodging_kzt = _lodging(row, plan, stays, trip.days)
        leg = plan.depart_leg
        row.depart_mode = TravelMode(leg.mode.value) if leg else None
        row.depart_minutes = leg.minutes if leg else None
        row.depart_distance_m = leg.distance_m if leg else None
        row.depart_cost_kzt = leg.cost_kzt if leg else None
        row.day_mode = TravelMode(state.day_mode.value) if state.day_mode else None
        row.leg_modes = {k: m.value for k, m in state.leg_modes.items()}
        row.version += 1
        # the weather reference of a re-planned day is its plan today (phase 4)
        row.weather_score = day_score(cfg, view_of_planned(plan, by_id))

        ordered: list[PlanItem] = []
        for pos, it in enumerate(plan.items):
            kept = next((i for i in state.items if i.place_id == it.place_id), None)
            item = items_by_id.get(kept.item_id) if kept and kept.item_id is not None else None
            if item is None:
                item = PlanItem(place_id=it.place_id)
            # a replaced point keeps its row (and id) but is another place now
            item.place_id = it.place_id
            item.position = pos
            item.kind, item.meal = ItemKind(it.kind), it.meal
            item.start_minute, item.duration_min, item.cost_kzt = (
                it.start_min, it.duration_min, it.cost_kzt)
            item.is_mandatory = kept.mandatory if kept else it.mandatory
            reason = kept.reason if kept else it.reason
            item.reason_code, item.reason_params = reason.code, dict(reason.params)
            item.alternatives = [
                {"segment": a.segment, "place_id": a.place_id, "cost_kzt": a.cost_kzt}
                for a in it.alternatives
            ]
            nxt = it.leg_to_next
            item.next_mode = TravelMode(nxt.mode.value) if nxt else None
            item.next_minutes = nxt.minutes if nxt else None
            item.next_distance_m = nxt.distance_m if nxt else None
            item.next_cost_kzt = nxt.cost_kzt if nxt else None
            ordered.append(item)
        row.items[:] = ordered


def _lodging(row: DayPlan, plan: PlannedDay, stays: list[StayInfo], days: int) -> int:
    """The planner's rule: an overnight trip sleeps in a guesthouse, other nights at the stay."""
    if plan.overnight:
        return plan.lodging_kzt
    if row.day_index < nights_of(days):
        stay = stay_for_night(stays, row.day_index)
        return stay.price_per_night_kzt if stay else 0
    return 0


def _sync_wishes(trip: Trip, by_id: dict[int, PlaceInfo]) -> None:
    """A wished place or dish is "in the plan" as long as some day has it."""
    in_plan = {i.place_id for d in trip.day_plans for i in d.items}
    served: set[int] = set()
    for pid in in_plan:
        if pid in by_id:
            served |= set(by_id[pid].dish_ids)
    for wish in trip.wishes:
        present = (
            wish.place_id in in_plan if wish.kind is WishKind.place else wish.dish_id in served
        )
        if present:
            wish.status, wish.unplaced_reason = WishStatus.planned, None
        elif wish.status is WishStatus.planned:
            wish.status, wish.unplaced_reason = WishStatus.unplaced, "removed"


def _refresh_budget_warnings(trip: Trip, cfg: RouteConfig) -> None:
    spends = [(d.day_index, d.entry_kzt + d.food_kzt + d.transport_kzt) for d in trip.day_plans]
    kept = [w for w in trip.warnings or [] if w["code"] not in ("day_over_budget",
                                                                 "trip_over_budget")]
    fresh = [
        {"code": w.code, "params": w.params}
        for w in budget_warnings(spends, trip.daily_budget_kzt, cfg)
    ]
    trip.warnings = [*kept, *fresh]


# --- replacements ------------------------------------------------------------------------------


@dataclass
class Replacement:
    place_id: int
    cost_kzt: int
    cost_delta_kzt: int
    distance_m: int
    same_category: bool


def replacements_for(db: Session, trip: Trip, item_id: int, deps: EditDeps) -> list[Replacement]:
    """Up to three places that could take the item's slot, best first (SSOT §4: "заменить
    точку — 3 альтернативы того же типа рядом")."""
    db.expire_all()  # rows as stored, not as this session happened to build them
    fresh = load_trip(db, trip.id)
    assert fresh is not None
    trip = fresh
    days = day_states(trip)
    state = next((s for s in days.values() if any(i.item_id == item_id for i in s.items)), None)
    if state is None:
        raise EditRejected("not_found")
    item = next(i for i in state.items if i.item_id == item_id)
    if item.status != "planned":
        raise EditRejected("item_done")
    published, by_id = load_places(db, trip)
    ctx = EditContext(deps.cfg, by_id, {i.place_id for s in days.values() for i in s.items})
    picked = replacement_candidates(
        state, item_id, trip_input(trip), published, ctx, metrics=deps.metrics,
        solver=deps.settings.route_solver,
    )
    old = by_id[item.place_id]
    base = item_cost(old, item.kind, state.segment, deps.cfg)
    out = []
    for p in picked:
        cost = item_cost(p, item.kind, state.segment, deps.cfg)
        out.append(Replacement(
            p.id, cost, cost - base, round(haversine_km(p.point, old.point) * 1000),
            p.category == old.category,
        ))
    return out
