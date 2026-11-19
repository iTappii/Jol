"""Route generation (SSOT §4). `generate_plan` is a pure function:

    TripInput + places + weather per day  ->  days with ordered points, legs, costs, reasons.

Steps, numbered as in the SSOT:
  3-4  wished places go on the best days (outdoor on clear days, indoor on rainy ones; excursions
       take a whole day and never the first or last one)
  5    events: phase 6
  6    every day is filled by score up to the pace, then lunch and dinner close by
  7    the points of a day are ordered with time windows (ordering.py); points that do not fit are
       dropped, wished ones are moved to another day or reported as "did not fit"
  8-9  alternatives in other budget segments, costs and over-budget warnings
  10   reasons as codes (explain.py renders them)
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

from app.domain.trip.budget import nights_of, stay_for_night
from app.domain.trip.config import RouteConfig
from app.domain.trip.ordering import DEPOT, MANDATORY_PENALTY, Node, Solution, Window, solve_day
from app.domain.trip.scoring import matched_styles, score
from app.domain.trip.travel import RoadMetrics, Travel, haversine_km
from app.domain.trip.types import (
    SEGMENTS,
    Alternative,
    Condition,
    DayWeather,
    Leg,
    Mode,
    PlaceInfo,
    PlannedDay,
    PlannedItem,
    PlanResult,
    Point,
    Reason,
    TripInput,
    Unplaced,
    Warning,
)
from app.domain.trip.weather import condition_at, place_weather_score

MEALS = ("lunch", "dinner")


BASE = "base"  # leg key of the stay; places are keyed by their id: "base>12", "12>15", "15>base"


def leg_key(a: str, b: str) -> str:
    return f"{a}>{b}"


@dataclass
class _Pick:
    place: PlaceInfo
    mandatory: bool
    reason: Reason
    meal: str | None = None
    dish_id: int | None = None  # the wished dish this meal fulfils
    #: A point already visited (or skipped) today: it stays exactly as it was and is not
    #: re-planned (phase 3, editing a day that is under way).
    fixed: PlannedItem | None = None


@dataclass
class _Day:
    index: int
    date: date | None
    weather: DayWeather
    base: Point
    stay_ref: int | None
    start_min: int
    end_min: int
    sights: list[_Pick] = field(default_factory=list)
    meals: list[_Pick] = field(default_factory=list)
    #: Weather of the other cells (mountains, other towns) that day: cell key -> weather. A place
    #: whose cell is missing here is judged by `weather`, the city's.
    cell_weather: dict[str, DayWeather] = field(default_factory=dict)
    excursion: PlaceInfo | None = None
    overnight: bool = False
    # Day under way: the rest of the day starts where and when the last fixed point ended.
    origin: Point | None = None
    origin_key: str | None = None
    solve_from: int | None = None

    @property
    def weekday(self) -> int | None:
        return self.date.weekday() if self.date else None

    @property
    def is_excursion(self) -> bool:
        return self.excursion is not None

    def points(self) -> list[Point]:
        return [p.place.point for p in self.sights]


def _km(a: Point, b: Point) -> float:
    return haversine_km(a, b)


def _windows(
    place: PlaceInfo,
    weekday: int | None,
    lo: int,
    hi: int,
    duration: int,
    start_limit: tuple[int, int] | None = None,
) -> list[Window]:
    """Allowed visit *start* times for one day: opening hours x day window (x meal window)."""
    if place.hours is None or weekday is None:
        spans = [(lo, hi)]
    else:
        spans = []
        yesterday = place.hours[(weekday - 1) % 7]
        for i in yesterday:  # opened yesterday, still open after midnight
            if i.end > 1440:
                spans.append((0, i.end - 1440))
        for i in place.hours[weekday]:
            spans.append((i.start, min(i.end, 1440 + 1440)))
    out: list[Window] = []
    for s, e in sorted(spans):
        a = max(s, lo)
        b = min(e, hi) - duration
        if start_limit:
            a, b = max(a, start_limit[0]), min(b, start_limit[1])
        if b >= a:
            if out and a <= out[-1][1] + 1:
                out[-1] = (out[-1][0], max(out[-1][1], b))
            else:
                out.append((a, b))
    return out


class _Planner:
    def __init__(
        self,
        trip: TripInput,
        places: list[PlaceInfo],
        weather: list[DayWeather],
        cfg: RouteConfig,
        metrics: RoadMetrics | None,
        solver: str,
        cell_weather: dict[str, list[DayWeather]] | None = None,
    ) -> None:
        self.trip, self.cfg, self.solver = trip, cfg, solver
        self.cell_weather_in = cell_weather or {}
        self.travel = Travel(cfg, trip.segment, trip.transport, metrics)
        self.by_id = {p.id: p for p in places}
        self.places = places
        self.pace = cfg.day.pace[trip.pace]
        self.used: set[int] = set()
        self.unplaced: list[Unplaced] = []
        self.warnings: list[Warning] = []
        self.fulfilled_places: set[int] = set()
        self.fulfilled_dishes: set[int] = set()
        self._score_cache: dict[tuple[int, str], float] = {}
        # The tourist's own transport choices (phase 3): one mode for the whole day and/or for
        # single legs, keyed "base>12" / "12>15" / "15>base" so they survive re-ordering.
        self.day_mode: Mode | None = None
        self.leg_modes: dict[str, Mode] = {}
        self.days = self._init_days(weather)

    # -- setup -----------------------------------------------------------------------------------

    def _init_days(self, weather: list[DayWeather]) -> list[_Day]:
        t, d = self.trip, self.cfg.day
        nights = nights_of(t.days)
        center = Point(*d.center)
        days = []
        for i in range(t.days):
            stay = (
                stay_for_night(t.stays, min(i, nights - 1))
                if nights
                else (t.stays[0] if t.stays else None)
            )
            days.append(
                _Day(
                    index=i,
                    date=(t.start_date + timedelta(days=i)) if t.start_date else None,
                    weather=weather[i],
                    base=stay.point if stay else center,
                    stay_ref=stay.ref if stay else None,
                    start_min=d.start_minute,
                    end_min=d.end_minute,
                    cell_weather={
                        k: v[i] for k, v in self.cell_weather_in.items() if i < len(v)
                    },
                )
            )
        return days

    # -- scoring helpers -------------------------------------------------------------------------

    def _place_weather(self, place: PlaceInfo, day: _Day) -> DayWeather:
        """The weather that counts for this place: its own cell's, else the city's."""
        return condition_at(place, day.weather, day.cell_weather, self.cfg)

    def _weather_score(self, place: PlaceInfo, day: _Day) -> float:
        return place_weather_score(self.cfg, self._place_weather(place, day).condition, place)

    def _score(self, place: PlaceInfo, day: _Day) -> float:
        weather = self._place_weather(place, day)
        key = (place.id, weather.condition.value)
        if key not in self._score_cache:
            self._score_cache[key] = score(self.cfg, place, self.trip, weather)
        return self._score_cache[key]

    def _proximity(self, place: PlaceInfo, day: _Day, weight: float, radius: float) -> float:
        anchors = day.points() or ([day.excursion.point] if day.excursion else [])
        if not anchors:
            return 0.0
        d = min(_km(place.point, a) for a in anchors)
        return weight * max(0.0, 1 - d / radius)

    def _visit_min(self, place: PlaceInfo, *, excursion: bool = False) -> int:
        d = self.cfg.day
        if place.visit_min:
            return place.visit_min
        if excursion:
            return d.default_excursion_visit_min
        return d.default_meal_min if place.is_food else d.default_visit_min

    def _sight_windows(self, place: PlaceInfo, day: _Day) -> list[Window]:
        return _windows(
            place,
            day.weekday,
            day.start_min,
            day.end_min,
            self._visit_min(place, excursion=place.is_day_trip),
        )

    def _meal_windows(self, place: PlaceInfo, day: _Day, meal: str) -> list[Window]:
        lim = self.cfg.day.lunch_start if meal == "lunch" else self.cfg.day.dinner_start
        return _windows(
            place, day.weekday, day.start_min, day.end_min, self._visit_min(place), start_limit=lim
        )

    def _sight_capacity(self, day: _Day, cap: int) -> bool:
        return not day.is_excursion and len(day.sights) < cap

    # -- 3-4: wished places and excursions ------------------------------------------------------

    def _place_wishes(self) -> None:
        wished: list[PlaceInfo] = []
        for pid in dict.fromkeys(self.trip.wish_place_ids):
            place = self.by_id.get(pid)
            if place is None:
                self.unplaced.append(Unplaced("place", pid, "not_available"))
            else:
                wished.append(place)

        for place in (p for p in wished if p.is_day_trip):
            self._place_excursion(place)
        for place in (p for p in wished if not p.is_day_trip and not p.is_food):
            self._place_sight_wish(place)
        for place in (p for p in wished if p.is_food):
            if not self._assign_meal(place, _Pick(place, True, Reason("wish"))):
                self.unplaced.append(Unplaced("place", place.id, "no_meal_slot"))
            else:
                self.fulfilled_places.add(place.id)

    def _place_excursion(self, place: PlaceInfo) -> None:
        n = len(self.days)
        if n < 3:
            self.unplaced.append(Unplaced("place", place.id, "trip_too_short"))
            return
        ex = self.cfg.day.excursion
        best: tuple[float, int] | None = None
        closed_everywhere = True
        storm_blocked = False
        for day in self.days[1:-1]:
            if day.is_excursion or day.sights:
                continue
            if not _windows(
                place,
                day.weekday,
                ex.start_minute,
                ex.end_minute,
                self._visit_min(place, excursion=True),
            ):
                continue
            closed_everywhere = False
            if self._place_weather(place, day).condition is Condition.storm:
                storm_blocked = True  # SSOT §5: a mountain trip is not put on a storm day
                continue
            key = (self._score(place, day), -day.index)
            if best is None or key > (best[0], -best[1]):
                best = (key[0], day.index)
        if best is None:
            free = [d for d in self.days[1:-1] if not d.is_excursion and not d.sights]
            if free and closed_everywhere:
                reason = "closed"
            elif storm_blocked:
                reason = "bad_weather"
                self.warnings.append(Warning("excursion_storm", {"place_id": place.id}))
            else:
                reason = "no_excursion_day"
            self.unplaced.append(Unplaced("place", place.id, reason))
            return
        day = self.days[best[1]]
        day.excursion = place
        day.overnight = "overnight" in place.tags
        day.start_min, day.end_min = ex.start_minute, ex.end_minute
        if day.overnight and day.index + 1 < n:
            self.days[day.index + 1].start_min = ex.next_day_start_minute
        day.sights.append(_Pick(place, True, Reason("excursion")))
        self.used.add(place.id)
        self.fulfilled_places.add(place.id)

    def _place_sight_wish(self, place: PlaceInfo) -> None:
        day = self._best_day(place, self.cfg.day.hard_cap_sights)
        if day is None:
            open_somewhere = any(self._sight_windows(place, d) for d in self.days)
            self.unplaced.append(
                Unplaced("place", place.id, "no_capacity" if open_somewhere else "closed")
            )
            return
        day.sights.append(_Pick(place, True, Reason("wish")))
        self.used.add(place.id)
        self.fulfilled_places.add(place.id)

    def _best_day(
        self, place: PlaceInfo, cap: int, exclude: frozenset[int] | set[int] = frozenset()
    ) -> _Day | None:
        c = self.cfg.day
        best, best_key = None, None
        for day in self.days:
            if day.index in exclude or not self._sight_capacity(day, cap):
                continue
            if not self._sight_windows(place, day):
                continue
            s = self._score(place, day) + self._proximity(
                place, day, c.proximity_bonus, c.fill_radius_km
            )
            key = (round(s, 6), -len(day.sights), -day.index)
            if best_key is None or key > best_key:
                best, best_key = day, key
        return best

    # -- dishes and meals ------------------------------------------------------------------------

    def _meal_slots_free(self, day: _Day) -> list[str]:
        taken = {m.meal for m in day.meals}
        free = [m for m in MEALS if m not in taken]
        if day.is_excursion:
            return [m for m in free if m == "lunch"] if not day.overnight else free[:1]
        return free

    def _assign_meal(
        self, place: PlaceInfo, pick: _Pick, exclude: frozenset[int] | set[int] = frozenset()
    ) -> bool:
        c = self.cfg.day
        best, best_key = None, None
        for day in self.days:
            if day.index in exclude:
                continue
            for meal in self._meal_slots_free(day):
                if not self._meal_windows(place, day, meal):
                    continue
                if (
                    day.is_excursion
                    and _km(place.point, day.excursion.point) > c.food_fallback_radius_km
                ):
                    continue
                s = self._score(place, day) + self._proximity(
                    place, day, c.food_proximity_bonus, c.food_radius_km
                )
                key = (round(s, 6), meal == "lunch", -day.index)
                if best_key is None or key > best_key:
                    best, best_key = (day, meal), key
        if best is None:
            return False
        day, meal = best
        pick.meal = meal
        if pick.reason.code not in ("wish", "dish"):
            pick.reason = Reason(f"meal_{meal}")
        day.meals.append(pick)
        self.used.add(place.id)
        return True

    def _place_dish_wishes(self) -> None:
        for dish_id in dict.fromkeys(self.trip.wish_dish_ids):
            serving = [p for p in self.places if dish_id in p.dish_ids and p.is_food]
            planned = next(
                (m for d in self.days for m in d.meals if dish_id in m.place.dish_ids), None
            )
            if planned is not None:  # a restaurant already in the plan serves it
                self.fulfilled_dishes.add(dish_id)
                continue
            if not serving:
                self.unplaced.append(Unplaced("dish", dish_id, "no_place_for_dish"))
                continue
            # best restaurant first: the budget component prefers the tourist's segment
            ranked = sorted(
                (p for p in serving if p.id not in self.used),
                key=lambda p: -(self._score(p, self.days[0]) if self.days else 0),
            )
            done = False
            for place in ranked:
                pick = _Pick(place, True, Reason("dish", {"dish_id": dish_id}), dish_id=dish_id)
                if self._assign_meal(place, pick):
                    self.fulfilled_dishes.add(dish_id)
                    self.fulfilled_places.add(place.id)
                    done = True
                    break
            if not done:
                self.unplaced.append(Unplaced("dish", dish_id, "no_meal_slot"))

    # -- 6: fill days ---------------------------------------------------------------------------

    def _fill_sights(self) -> None:
        c = self.cfg.day
        candidates = [p for p in self.places if not p.is_food and not p.is_day_trip]
        factor = 1.0  # widens when a day below its minimum has nothing close enough left
        while True:
            best, best_key = None, None
            starving = False
            for day in self.days:
                if day.is_excursion:
                    target_max = len(day.sights) + (
                        c.excursion.fill_max_sights if len(day.sights) == 1 else 0
                    )
                    below_min, radius = False, c.excursion.fill_radius_km
                else:
                    target_max = self.pace.max_sights
                    below_min, radius = len(day.sights) < self.pace.min_sights, c.fill_radius_km
                if len(day.sights) >= target_max:
                    continue
                anchors = day.points()
                reach = radius * (factor if below_min else 1.0)
                for p in candidates:
                    if p.id in self.used or not self._sight_windows(p, day):
                        continue
                    if self._weather_score(p, day) < c.fill_min_weather:
                        continue  # no hard weather for a filler, even on a short day
                    if anchors and min(_km(p.point, a) for a in anchors) > reach:
                        continue
                    s = self._score(p, day) + self._proximity(p, day, c.proximity_bonus, radius)
                    if not below_min and s < c.fill_min_score:
                        continue
                    key = (below_min, round(s, 6), -day.index)
                    if best_key is None or key > best_key:
                        best, best_key = (day, p), key
                starving = starving or (below_min and best_key is None)
            if best is None:
                if starving and factor < 64:
                    factor *= 2
                    continue
                return
            day, place = best
            day.sights.append(_Pick(place, False, self._filler_reason(place, day)))
            self.used.add(place.id)
            factor = 1.0

    def _filler_reason(self, place: PlaceInfo, day: _Day) -> Reason:
        styles = matched_styles(self.cfg, place, self.trip.styles)
        if styles:
            return Reason("interest", {"style": styles[0]})
        cond = self._place_weather(place, day).condition.value
        if cond == "clear" and place.weather_type == "outdoor":
            return Reason("weather_clear")
        if place.weather_type == "indoor" and cond in ("rain", "storm"):
            return Reason("weather_rain")
        if place.weather_type == "indoor" and cond in ("heat", "frost"):
            return Reason(f"weather_{cond}")
        if (place.rating or 0) >= 4.5:
            return Reason("top_rated")
        return Reason("popular")

    def _fill_meals(self) -> None:
        c = self.cfg.day
        food = [p for p in self.places if p.is_food]
        for day in self.days:
            for meal in self._meal_slots_free(day):
                if len(day.meals) >= c.max_meals:
                    break
                anchors = day.points() or [day.base]
                limit = c.food_fallback_radius_km
                best, best_key = None, None
                for p in food:
                    if p.id in self.used or not self._meal_windows(p, day, meal):
                        continue
                    d = min(_km(p.point, a) for a in anchors)
                    if d > limit:
                        continue
                    s = self._score(p, day) + c.food_proximity_bonus * max(
                        0.0, 1 - d / c.food_radius_km
                    )
                    key = (round(s, 6), -p.id)
                    if best_key is None or key > best_key:
                        best, best_key = p, key
                if best is not None:
                    day.meals.append(_Pick(best, False, Reason(f"meal_{meal}"), meal=meal))
                    self.used.add(best.id)

    # -- 7: order each day ----------------------------------------------------------------------

    def _forced_mode(self, a: str, b: str) -> Mode | None:
        return self.leg_modes.get(leg_key(a, b)) or self.day_mode

    def _nodes(self, day: _Day) -> tuple[list[_Pick], list[Node]]:
        picks = [p for p in (*day.sights, *day.meals) if p.fixed is None]
        nodes = []
        for pk in picks:
            if pk.meal:
                windows = self._meal_windows(pk.place, day, pk.meal)
                base_pen = self.cfg.day.drop_penalty_meal
            else:
                windows = self._sight_windows(pk.place, day)
                base_pen = self.cfg.day.drop_penalty_sight + round(
                    100 * self._score(pk.place, day)
                )
            nodes.append(
                Node(
                    duration=self._visit_min(pk.place, excursion=pk.place.is_day_trip),
                    windows=windows,
                    penalty=MANDATORY_PENALTY if pk.mandatory else base_pen,
                )
            )
        return picks, nodes

    def _solve(self, day: _Day) -> tuple[list[_Pick], Solution]:
        picks, nodes = self._nodes(day)
        origin = day.origin or day.base
        self.travel.metrics.prefetch([day.base, origin, *(pk.place.point for pk in picks)])

        # DEPOT is the stay when it is the end of the day, and the last fixed point (or the stay)
        # when it is the start: only the first leg differs.
        def point(i: int, *, end: bool = False) -> Point:
            if i == DEPOT:
                return day.base if end else origin
            return picks[i].place.point

        def key(i: int, *, end: bool = False) -> str:
            if i == DEPOT:
                return BASE if end else (day.origin_key or BASE)
            return str(picks[i].place.id)

        cache: dict[tuple[int, int], int] = {}

        def travel(i: int, j: int) -> int:
            if (i, j) not in cache:
                cache[i, j] = self.travel.minutes_between(
                    point(i),
                    point(j, end=True),
                    excursion_day=day.is_excursion,
                    mode=self._forced_mode(key(i), key(j, end=True)),
                )
            return cache[i, j]

        sol = solve_day(
            nodes,
            travel,
            day.solve_from if day.solve_from is not None else day.start_min,
            day.end_min,
            ignore_return=day.overnight,
            backend=self.solver,
        )
        return picks, sol

    def _order_days(self) -> list[tuple[list[_Pick], Solution]]:
        tried: dict[int, set[int]] = defaultdict(set)  # place id -> day indexes already tried
        solved: dict[int, tuple[list[_Pick], Solution]] = {}
        for _ in range(len(self.days) * 12 + 1):
            for day in self.days:
                solved[day.index] = self._solve(day)
            moved = False
            for day in self.days:
                picks, sol = solved[day.index]
                for k in sol.dropped:
                    pk = picks[k]
                    if not pk.mandatory:
                        continue
                    if pk.place.is_day_trip:
                        day.sights.remove(pk)
                        self.used.discard(pk.place.id)
                        self.fulfilled_places.discard(pk.place.id)
                        self.unplaced.append(Unplaced("place", pk.place.id, "no_time"))
                        continue
                    tried[pk.place.id].add(day.index)
                    (day.meals if pk.meal else day.sights).remove(pk)
                    self.used.discard(pk.place.id)
                    ok = (
                        self._assign_meal(pk.place, pk, exclude=tried[pk.place.id])
                        if pk.meal
                        else self._reassign_sight(pk, tried[pk.place.id])
                    )
                    if not ok:
                        self.fulfilled_places.discard(pk.place.id)
                        if pk.dish_id is not None:
                            self.fulfilled_dishes.discard(pk.dish_id)
                            self.unplaced.append(Unplaced("dish", pk.dish_id, "no_time"))
                        else:
                            self.unplaced.append(Unplaced("place", pk.place.id, "no_time"))
                    moved = True
            if not moved:
                break
        return [solved[d.index] for d in self.days]

    def _reassign_sight(self, pick: _Pick, exclude: set[int]) -> bool:
        day = self._best_day(pick.place, self.cfg.day.hard_cap_sights, exclude)
        if day is None:
            return False
        day.sights.append(pick)
        self.used.add(pick.place.id)
        return True

    # -- 8-9: legs, costs, alternatives ---------------------------------------------------------

    def _build_day(self, day: _Day, picks: list[_Pick], sol: Solution) -> PlannedDay:
        t, cfg = self.trip, self.cfg
        items: list[PlannedItem] = sorted(
            (pk.fixed for pk in (*day.sights, *day.meals) if pk.fixed is not None),
            key=lambda i: i.start_min,
        )
        for k, start in zip(sol.order, sol.starts, strict=True):
            pk = picks[k]
            p = pk.place
            if pk.meal:
                cost = (
                    p.avg_check_kzt
                    if p.avg_check_kzt is not None
                    else cfg.food.default_check_kzt[t.segment]
                )
            else:
                cost = p.entry_price_kzt or 0
            items.append(
                PlannedItem(
                    place_id=p.id,
                    kind="meal" if pk.meal else "sight",
                    meal=pk.meal,
                    start_min=start,
                    duration_min=self._visit_min(p, excursion=p.is_day_trip),
                    mandatory=pk.mandatory,
                    cost_kzt=cost,
                    reason=pk.reason,
                )
            )

        points = [self.by_id[i.place_id].point for i in items]
        legs: list[Leg] = []
        chain = [day.base, *points, day.base]
        keys = [BASE, *(str(i.place_id) for i in items), BASE]
        for (a, b), (ka, kb) in zip(
            zip(chain, chain[1:], strict=False), zip(keys, keys[1:], strict=False), strict=False
        ):
            legs.append(
                self.travel.leg(
                    a, b, excursion_day=day.is_excursion, mode=self._forced_mode(ka, kb)
                )
            )
        if day.overnight and legs:
            legs = legs[:-1]  # the way back happens the next day

        if day.is_excursion:
            # Tour/transfer legs share the day's price; on an overnight trip only the way there
            # is taken today, so it carries the whole price.
            price = cfg.travel.excursion_transport_kzt[t.segment]
            transfer_ix = [i for i, leg in enumerate(legs) if leg.mode is Mode.transfer]
            if transfer_ix:
                share = price if day.overnight else price // len(transfer_ix)
                for n, i in enumerate(transfer_ix):
                    cost = share if (not day.overnight or n == 0) else 0
                    legs[i] = Leg(legs[i].mode, legs[i].minutes, legs[i].distance_m, cost)

        depart = legs[0] if legs else None
        for item, leg in zip(items, legs[1:], strict=False):
            item.leg_to_next = leg

        planned = PlannedDay(
            index=day.index,
            date=day.date,
            weather=day.weather,
            base=day.base,
            stay_ref=day.stay_ref,
            segment=t.segment,
            theme=self._theme(day, items),
            is_excursion=day.is_excursion,
            overnight=day.overnight,
            items=items,
            cell_weather=dict(day.cell_weather),
            depart_leg=depart,
        )
        planned.entry_kzt = sum(i.cost_kzt for i in items if i.kind == "sight")
        meals = [i for i in items if i.kind == "meal"]
        missing = max(0, cfg.day.max_meals - len(meals))
        planned.food_kzt = (
            sum(i.cost_kzt for i in meals) + missing * cfg.food.default_check_kzt[t.segment]
        )
        planned.transport_kzt = (depart.cost_kzt if depart else 0) + sum(
            i.leg_to_next.cost_kzt for i in items if i.leg_to_next
        )
        nights = nights_of(t.days)
        if day.overnight:
            planned.lodging_kzt = cfg.travel.guesthouse_night_kzt[t.segment]
            self.warnings.append(Warning("overnight_needed", {"place_id": day.excursion.id}))
        elif day.index < nights:
            stay = stay_for_night(t.stays, day.index)
            planned.lodging_kzt = stay.price_per_night_kzt if stay else 0
        self._add_alternatives(planned)
        return planned

    def _theme(self, day: _Day, items: list[PlannedItem]) -> str:
        if day.is_excursion:
            return "excursion"
        sights = [self.by_id[i.place_id] for i in items if i.kind == "sight"]
        if not sights:
            return "food" if items else "mixed"
        if day.weather.condition.value in ("rain", "storm") and all(
            p.weather_type == "indoor" for p in sights
        ):
            return "rainy"
        counts = {
            "mountains": sum("mountains" in p.tags for p in sights),
            "nature": sum(bool({"nature", "views"} & p.tags) for p in sights),
            "history": sum(bool({"history", "culture", "religion"} & p.tags) for p in sights),
            "city": sum(bool({"city", "shopping"} & p.tags) for p in sights),
        }
        top = max(counts.values())
        if top == 0:
            return "mixed"
        return next(k for k in ("mountains", "nature", "history", "city") if counts[k] == top)

    def _add_alternatives(self, day: PlannedDay) -> None:
        """Same kind of place in the other budget segments, nearby (SSOT §4 step 8)."""
        c = self.cfg.alternatives
        in_plan = self.used
        for item in day.items:
            place = self.by_id[item.place_id]
            if item.kind == "sight" and not (place.entry_price_kzt or 0):
                continue
            radius = c.food_radius_km if item.kind == "meal" else c.radius_km
            for segment in SEGMENTS:
                if segment == (place.segment or self.trip.segment):
                    continue
                options = [
                    q
                    for q in self.places
                    if q.id != place.id
                    and q.id not in in_plan
                    and q.segment == segment
                    and (q.is_food if item.kind == "meal" else q.category == place.category)
                    and _km(q.point, place.point) <= radius
                ]
                if not options:
                    continue
                q = max(options, key=lambda o: (o.rating or 0, -_km(o.point, place.point)))
                cost = q.avg_check_kzt if item.kind == "meal" else q.entry_price_kzt
                if cost is None and item.kind == "meal":
                    cost = self.cfg.food.default_check_kzt[segment]
                item.alternatives.append(Alternative(segment, q.id, cost or 0))

    # -- run -------------------------------------------------------------------------------------

    def run(self) -> PlanResult:
        self._place_wishes()
        self._place_dish_wishes()
        self._fill_sights()
        self._fill_meals()
        solved = self._order_days()
        days = [
            self._build_day(d, picks, sol)
            for d, (picks, sol) in zip(self.days, solved, strict=True)
        ]
        spends = [(d.index, d.spend_kzt) for d in days]
        self.warnings.extend(budget_warnings(spends, self.trip.daily_budget_kzt, self.cfg))
        return PlanResult(
            days, self.unplaced, self.warnings, self.fulfilled_places, self.fulfilled_dishes
        )


def budget_warnings(
    spends: list[tuple[int, int]], daily_budget_kzt: int | None, cfg: RouteConfig
) -> list[Warning]:
    """SSOT §4 step 9: warn when a day, or the whole plan, is over the budget by more than 15%.
    `spends` is (day index, entries + food + transport) per day."""
    if not daily_budget_kzt:
        return []
    limit = daily_budget_kzt * (1 + cfg.budget.overspend_warn_pct / 100)
    out = [
        Warning("day_over_budget", {"day": i, "spend_kzt": s, "budget_kzt": daily_budget_kzt})
        for i, s in spends
        if s > limit
    ]
    total = sum(s for _, s in spends)
    if total > limit * len(spends):
        out.append(
            Warning(
                "trip_over_budget",
                {"spend_kzt": total, "budget_kzt": daily_budget_kzt * len(spends)},
            )
        )
    return out


def generate_plan(
    trip: TripInput,
    places: list[PlaceInfo],
    weather: list[DayWeather],
    cfg: RouteConfig,
    *,
    metrics: RoadMetrics | None = None,
    solver: str = "auto",
    cell_weather: dict[str, list[DayWeather]] | None = None,
) -> PlanResult:
    """`weather` is the city's, one per day. `cell_weather` (cell key -> one per day) is the
    weather of the other cells; places in a cell not listed are judged by the city's."""
    if len(weather) != trip.days:
        raise ValueError("need one DayWeather per day")
    if any(len(v) != trip.days for v in (cell_weather or {}).values()):
        raise ValueError("need one DayWeather per day in every cell")
    if trip.segment not in SEGMENTS or trip.pace not in cfg.day.pace:
        raise ValueError("unknown segment or pace")
    return _Planner(trip, places, weather, cfg, metrics, solver, cell_weather).run()
