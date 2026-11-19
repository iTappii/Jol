"""Editing one day of a saved plan (SSOT §4 "Действия пользователя с маршрутом", phase 3).

Pure functions on plain data, like the generator: the service layer turns database rows into
`DayState`s, applies the tourist's operations here, and stores what comes out.

    ops (remove / add / replace / move / segment / modes / rebuild / status)
        -> `apply_op` changes `DayState`s and marks the structural ones dirty
        -> `replan` orders a dirty day again with the generator's own machinery (time windows,
           legs, costs, alternatives) and returns a `PlannedDay`

Rules that keep an edit predictable:

* Whatever the tourist did not touch stays in the day. Points are never silently dropped by an
  edit: if the result cannot be scheduled, `EditError("does_not_fit")` is raised instead.
* Points already marked visited or skipped are *fixed*: they keep their time and place in the
  day, and the rest of the day is planned from where the last of them ended.
* "Rebuild" is the one operation that may swap points: it re-picks everything that is neither
  wished, chosen by the tourist nor already done.
"""

import copy
import dataclasses
from dataclasses import dataclass, field
from datetime import date

from app.domain.trip.config import RouteConfig
from app.domain.trip.planner import BASE, _Day, _Pick, _Planner, leg_key
from app.domain.trip.travel import RoadMetrics, haversine_km
from app.domain.trip.types import (
    SEGMENTS,
    DayWeather,
    Mode,
    PlaceInfo,
    PlannedDay,
    PlannedItem,
    Point,
    Reason,
    TripInput,
)

STATUSES = ("planned", "visited", "skipped")
#: Modes a tourist can pick for a leg. `transfer` is the tour/transfer of an excursion day and is
#: chosen by the planner only.
CHOOSABLE_MODES = (Mode.walk, Mode.transit, Mode.taxi, Mode.car)
MEALS = ("lunch", "dinner")


class EditError(Exception):
    """An operation that cannot be applied. `code` is stable (the app and the texts key on it)."""

    def __init__(self, code: str, **params: str | int) -> None:
        super().__init__(code)
        self.code = code
        self.params = params


@dataclass
class ItemState:
    place_id: int
    kind: str  # sight | meal
    meal: str | None
    #: Wished, chosen by the tourist, or the day's excursion: kept by "rebuild".
    mandatory: bool
    reason: Reason
    status: str = "planned"
    start_min: int = 0
    duration_min: int = 60
    cost_kzt: int = 0
    alternatives: list[dict] = field(default_factory=list)
    item_id: int | None = None  # database id; None for a point added in this edit


@dataclass
class DayState:
    day_id: int
    index: int
    date: date | None
    weather: DayWeather
    base: Point
    stay_ref: int | None
    segment: str
    is_excursion: bool
    overnight: bool
    #: The day before was an overnight trip: this day starts later (cfg.day.excursion).
    prev_overnight: bool
    items: list[ItemState]
    day_mode: Mode | None = None
    leg_modes: dict[str, Mode] = field(default_factory=dict)
    #: Weather of the other cells that day (see `_Day.cell_weather`).
    cell_weather: dict[str, DayWeather] = field(default_factory=dict)
    structural: bool = False  # something other than a status mark changed: plan this day again
    rebuild: bool = False


@dataclass(frozen=True)
class Op:
    op: str  # remove | add | replace | move | swap_days | set_status | set_leg_mode |
    #          set_day_mode | set_segment | rebuild
    day_id: int
    item_id: int | None = None  # the point; for set_leg_mode the point the leg starts at
    place_id: int | None = None
    to_day_id: int | None = None
    mode: Mode | None = None  # None clears an override
    segment: str | None = None
    status: str | None = None


@dataclass
class EditContext:
    cfg: RouteConfig
    by_id: dict[int, PlaceInfo]  # every place the plan or the ops refer to
    used: set[int]  # place ids in the whole trip plan; kept up to date by `apply_op`


# --- helpers ------------------------------------------------------------------------------------


def window_for(day: DayState, cfg: RouteConfig) -> tuple[int, int]:
    """(start, end) of the day in minutes from midnight."""
    if day.is_excursion:
        return cfg.day.excursion.start_minute, cfg.day.excursion.end_minute
    start = cfg.day.excursion.next_day_start_minute if day.prev_overnight else cfg.day.start_minute
    return start, cfg.day.end_minute


def _find(day: DayState, item_id: int | None) -> ItemState:
    for item in day.items:
        if item_id is not None and item.item_id == item_id:
            return item
    raise EditError("not_found")


def _is_excursion_item(day: DayState, item: ItemState, ctx: EditContext) -> bool:
    return day.is_excursion and ctx.by_id[item.place_id].is_day_trip


def _free_meal(day: DayState, prefer: str | None = None) -> str:
    taken = {i.meal for i in day.items if i.meal}
    free = [m for m in MEALS if m not in taken]
    if day.is_excursion:
        free = [m for m in free if m == "lunch"] if not day.overnight else free[:1]
    if prefer in free:
        return str(prefer)
    if not free:
        raise EditError("no_meal_slot")
    return free[0]


def _place(ctx: EditContext, place_id: int | None) -> PlaceInfo:
    place = ctx.by_id.get(place_id) if place_id is not None else None
    if place is None:
        raise EditError("not_found")
    return place


def _end_excursion_if_gone(day: DayState, ctx: EditContext) -> None:
    """An excursion day without its excursion place is an ordinary day."""
    if day.is_excursion and not any(ctx.by_id[i.place_id].is_day_trip for i in day.items):
        day.is_excursion = False
        day.overnight = False


# --- operations ---------------------------------------------------------------------------------


def apply_op(days: dict[int, DayState], op: Op, ctx: EditContext) -> None:
    """Applies one operation to the loaded days. Raises `EditError` and changes nothing it has
    not finished when the operation is not allowed."""
    day = days.get(op.day_id)
    if day is None:
        raise EditError("not_found")

    if op.op == "set_status":
        if op.status not in STATUSES:
            raise EditError("bad_request")
        _find(day, op.item_id).status = str(op.status)
        return  # a mark, not an edit: the plan itself does not change

    if op.op == "remove":
        item = _find(day, op.item_id)
        day.items.remove(item)
        ctx.used.discard(item.place_id)
        _end_excursion_if_gone(day, ctx)
    elif op.op == "add":
        place = _place(ctx, op.place_id)
        if place.is_day_trip:
            raise EditError("day_trip_not_addable")
        if place.id in ctx.used:
            raise EditError("duplicate")
        item = ItemState(
            place_id=place.id,
            kind="meal" if place.is_food else "sight",
            meal=_free_meal(day) if place.is_food else None,
            mandatory=True,
            reason=Reason("manual"),
        )
        day.items.append(item)
        ctx.used.add(place.id)
    elif op.op == "replace":
        item = _find(day, op.item_id)
        place = _place(ctx, op.place_id)
        if item.status != "planned":
            raise EditError("item_done")
        if _is_excursion_item(day, item, ctx) or place.is_day_trip:
            raise EditError("excursion_locked")
        if place.is_food != (item.kind == "meal"):
            raise EditError("kind_mismatch")
        if place.id in ctx.used and place.id != item.place_id:
            raise EditError("duplicate")
        ctx.used.discard(item.place_id)
        ctx.used.add(place.id)
        item.place_id, item.mandatory = place.id, True
        item.reason, item.alternatives = Reason("manual"), []
    elif op.op == "move":
        target = days.get(op.to_day_id) if op.to_day_id is not None else None
        if target is None:
            raise EditError("not_found")
        item = _find(day, op.item_id)
        if target is day:
            return
        if item.status != "planned":
            raise EditError("item_done")
        if _is_excursion_item(day, item, ctx):
            raise EditError("excursion_locked")
        if item.kind == "meal":
            item.meal = _free_meal(target, prefer=item.meal)
        day.items.remove(item)
        target.items.append(item)
        target.structural = True
    elif op.op == "swap_days":
        other = days.get(op.to_day_id) if op.to_day_id is not None else None
        if other is None:
            raise EditError("not_found")
        if other is day:
            raise EditError("bad_request")
        _swap_days(day, other, days)
        other.structural = True
    elif op.op == "set_segment":
        if op.segment not in SEGMENTS:
            raise EditError("bad_request")
        if op.segment != day.segment:
            _switch_segment(day, str(op.segment), ctx)
    elif op.op == "set_day_mode":
        _check_mode(op.mode)
        day.day_mode, day.leg_modes = op.mode, {}
    elif op.op == "set_leg_mode":
        _check_mode(op.mode)
        _set_leg_mode(day, op, ctx)
    elif op.op == "rebuild":
        day.rebuild = True
    else:
        raise EditError("bad_request")
    day.structural = True


def _swap_days(a: DayState, b: DayState, days: dict[int, DayState]) -> None:
    """Two days trade what is planned in them; each keeps its own date, weather, stay and budget
    segment (SSOT §5: "поменять дни местами"). Refused for a day that is under way, for the day
    trips that sleep over, and when a day trip would land on the first or last day."""
    for day in (a, b):
        if any(i.status != "planned" for i in day.items):
            raise EditError("item_done")
        if day.overnight or day.prev_overnight:
            raise EditError("swap_not_allowed")
    last = max(d.index for d in days.values())
    for src, dst in ((a, b), (b, a)):
        if src.is_excursion and dst.index in (0, last):
            raise EditError("excursion_locked")
    a.items, b.items = b.items, a.items
    a.is_excursion, b.is_excursion = b.is_excursion, a.is_excursion
    a.day_mode, b.day_mode = b.day_mode, a.day_mode
    a.leg_modes, b.leg_modes = b.leg_modes, a.leg_modes


def _check_mode(mode: Mode | None) -> None:
    if mode is not None and mode not in CHOOSABLE_MODES:
        raise EditError("bad_request")


def _set_leg_mode(day: DayState, op: Op, ctx: EditContext) -> None:
    """The leg that starts at `op.item_id` (None: the way out from the stay)."""
    if op.item_id is None:
        if not day.items:
            raise EditError("not_found")
        start, nxt = BASE, 0
    else:
        item = _find(day, op.item_id)
        start, nxt = str(item.place_id), day.items.index(item) + 1
    end = str(day.items[nxt].place_id) if nxt < len(day.items) else BASE
    key = leg_key(start, end)
    if op.mode is None:
        day.leg_modes.pop(key, None)
    else:
        day.leg_modes[key] = op.mode


def _switch_segment(day: DayState, segment: str, ctx: EditContext) -> None:
    """Swaps points for their stored alternative in the new segment. Wished places, points the
    tourist picked and points already done stay as they are."""
    for item in day.items:
        if item.status != "planned" or item.mandatory or _is_excursion_item(day, item, ctx):
            continue
        alt = next(
            (a for a in item.alternatives if a["segment"] == segment and a["place_id"] in ctx.by_id
             and a["place_id"] not in ctx.used),
            None,
        )
        if alt is None:
            continue
        ctx.used.discard(item.place_id)
        ctx.used.add(alt["place_id"])
        item.place_id, item.reason, item.alternatives = alt["place_id"], Reason("segment"), []
    day.segment = segment
    # a day-wide mode chosen under the old segment is the tourist's, so it stays; only the
    # defaults (walk / bus / taxi by segment) change


# --- planning one day ---------------------------------------------------------------------------


def _single_day_planner(
    day: DayState,
    trip: TripInput,
    places: list[PlaceInfo],
    ctx: EditContext,
    metrics: RoadMetrics | None,
    solver: str,
) -> tuple[_Planner, _Day]:
    """The generator, set up for this one day (its segment, weather, base and window)."""
    single = dataclasses.replace(
        trip, days=1, start_date=day.date, segment=day.segment, stays=[],
        wish_place_ids=[], wish_dish_ids=[],
    )
    planner = _Planner(single, places, [day.weather], ctx.cfg, metrics, solver)
    planner.by_id.update(ctx.by_id)  # places of the plan that may no longer be published
    start, end = window_for(day, ctx.cfg)
    pday = planner.days[0]
    pday.index, pday.date, pday.weather = day.index, day.date, day.weather
    pday.cell_weather = dict(day.cell_weather)
    pday.base, pday.stay_ref, pday.overnight = day.base, day.stay_ref, day.overnight
    pday.start_min, pday.end_min = start, end
    planner.day_mode, planner.leg_modes = day.day_mode, dict(day.leg_modes)
    return planner, pday


def _load_items(
    planner: _Planner, pday: _Day, day: DayState, ctx: EditContext, *, pinned: bool
) -> set[int]:
    """Items -> the generator's picks. Returns the place ids a rebuild is free to replace."""
    by_id = ctx.by_id
    replaceable: set[int] = set()
    fixed = sorted((i for i in day.items if i.status != "planned"), key=lambda i: i.start_min)
    for it in day.items:
        place = by_id[it.place_id]
        done = it.status != "planned"
        is_excursion = day.is_excursion and place.is_day_trip
        item = None
        if done:
            item = PlannedItem(
                place_id=place.id, kind=it.kind, meal=it.meal, start_min=it.start_min,
                duration_min=it.duration_min, mandatory=it.mandatory, cost_kzt=it.cost_kzt,
                reason=it.reason,
            )
        elif not pinned and not it.mandatory and not is_excursion:
            replaceable.add(place.id)
            continue
        dish = it.reason.params.get("dish_id")
        pick = _Pick(
            place, done or pinned or it.mandatory or is_excursion, it.reason, meal=it.meal,
            dish_id=int(dish) if dish is not None else None, fixed=item,
        )
        (pday.meals if it.meal else pday.sights).append(pick)
        planner.used.add(place.id)
        if is_excursion:
            pday.excursion = place
    if fixed:
        last = fixed[-1]
        pday.origin = by_id[last.place_id].point
        pday.origin_key = str(last.place_id)
        pday.solve_from = max(pday.start_min, last.start_min + last.duration_min)
    return replaceable


def replan(
    day: DayState,
    trip: TripInput,
    places: list[PlaceInfo],
    ctx: EditContext,
    *,
    used_elsewhere: set[int],
    metrics: RoadMetrics | None = None,
    solver: str = "auto",
) -> PlannedDay:
    """Orders the day again after an edit. `trip` carries the tourist's preferences (styles, pace,
    transport); the day's own segment, weather and base come from `day`. `used_elsewhere` are the
    places of the other days, which a rebuild must not pick again."""
    planner, pday = _single_day_planner(day, trip, places, ctx, metrics, solver)
    planner.used = set(used_elsewhere)
    replaceable = _load_items(planner, pday, day, ctx, pinned=not day.rebuild)

    if day.rebuild:
        planner.used |= replaceable  # first look for something different...
        planner._fill_sights()
        planner._fill_meals()
        planner.used -= replaceable  # ...but never leave the day emptier than it was
        if not pday.is_excursion and len(pday.sights) < planner.pace.min_sights:
            planner._fill_sights()
        if not pday.is_excursion and len(pday.meals) < ctx.cfg.day.max_meals:
            planner._fill_meals()

    solved = planner._order_days()
    if planner.unplaced:
        raise EditError("does_not_fit")
    return planner._build_day(pday, *solved[0])


def replacement_candidates(
    day: DayState,
    item_id: int,
    trip: TripInput,
    places: list[PlaceInfo],
    ctx: EditContext,
    *,
    metrics: RoadMetrics | None = None,
    solver: str = "auto",
) -> list[PlaceInfo]:
    """Up to `cfg.editing.replacement_count` places of the same kind close to the one being
    replaced, best first, each checked by planning the day with it."""
    cfg = ctx.cfg.editing
    item = _find(day, item_id)
    old = ctx.by_id[item.place_id]
    wants_food = item.kind == "meal"
    nearby = [
        p for p in places
        if p.id not in ctx.used and not p.is_day_trip and p.is_food == wants_food
        and haversine_km(p.point, old.point) <= cfg.replacement_radius_km
    ]
    planner, pday = _single_day_planner(day, trip, places, ctx, metrics, solver)

    def rank(p: PlaceInfo) -> tuple[bool, float]:
        closeness = 1 - haversine_km(p.point, old.point) / cfg.replacement_radius_km
        return (p.category == old.category, planner._score(p, pday) + 0.05 * closeness)

    nearby.sort(key=rank, reverse=True)
    pool = nearby[: cfg.replacement_pool]
    if metrics is not None:  # one matrix for the whole pool instead of one per candidate
        metrics.prefetch([day.base, *(ctx.by_id[i.place_id].point for i in day.items),
                          *(p.point for p in pool)])
    here = {i.place_id for i in day.items}
    chosen: list[PlaceInfo] = []
    for candidate in pool:
        trial_day = copy.deepcopy(day)
        trial_ctx = EditContext(ctx.cfg, ctx.by_id, set(ctx.used))
        try:
            apply_op({day.day_id: trial_day}, Op("replace", day.day_id, item_id=item_id,
                                                  place_id=candidate.id), trial_ctx)
            replan(trial_day, trip, places, trial_ctx, used_elsewhere=ctx.used - here,
                   metrics=metrics, solver=solver)
        except EditError:
            continue
        chosen.append(candidate)
        if len(chosen) == cfg.replacement_count:
            break
    return chosen


def check_ops(
    days: dict[int, DayState],
    ops: list[Op],
    trip: TripInput,
    places: list[PlaceInfo],
    ctx: EditContext,
    *,
    metrics: RoadMetrics | None = None,
    solver: str = "auto",
) -> bool:
    """Would these operations go through? Tried on copies: nothing in `days` or `ctx` changes.
    The weather proposals use this so that they only ever offer what can be applied."""
    trial = copy.deepcopy(days)
    trial_ctx = EditContext(
        ctx.cfg, ctx.by_id, {i.place_id for s in trial.values() for i in s.items}
    )
    try:
        for op in ops:
            apply_op(trial, op, trial_ctx)
        for state in trial.values():
            if not state.structural:
                continue
            elsewhere = {
                i.place_id for k, o in trial.items() if k != state.day_id for i in o.items
            }
            replan(state, trip, places, trial_ctx, used_elsewhere=elsewhere, metrics=metrics,
                   solver=solver)
    except EditError:
        return False
    return True
