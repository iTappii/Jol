"""Phase 4, domain level: weather by cell, the Medeu rink rule, the three triggers, "best time"
and safety warnings. Pure functions on the invented Almaty of trip_fixtures."""

from datetime import date, datetime, timedelta

import pytest
from trip_fixtures import CFG, almaty, place, trip, weather

from app.domain.trip.adapt import (
    DayView,
    best_time,
    day_score,
    indoor_candidates,
    needs_indoor,
    rain_radius_km,
    safety_warnings,
    storm_excursions,
    swap_candidates,
)
from app.domain.trip.dayedit import EditContext, EditError, Op, apply_op
from app.domain.trip.planner import generate_plan
from app.domain.trip.types import Condition, DayWeather, HourWeather
from app.domain.trip.weather import (
    cell_for,
    city_cell,
    parse_open_meteo_current,
    parse_open_meteo_hourly,
    place_cell,
    place_weather_score,
)

P = almaty()
ALL = list(P.values())
TODAY = date(2026, 6, 1)  # a Monday


def w(condition: str, *, source="forecast", **kw) -> DayWeather:
    base = weather(condition)[0]
    return DayWeather(source=source, condition=base.condition, t_max=kw.get("t_max", base.t_max),
                      t_min=kw.get("t_min", base.t_min), precip_prob=base.precip_prob,
                      wind_ms=kw.get("wind_ms", base.wind_ms), code=base.code)


# --- cells ---------------------------------------------------------------------------------------


def test_the_city_is_one_cell_and_the_mountains_are_others():
    city = city_cell(CFG)
    for key in ("panfilov", "museum-art", "mega", "kok-cafe", "republic-sq"):
        assert place_cell(CFG, P[key]).key == city.key, key
    keys = {place_cell(CFG, P[k]).key for k in ("medeu", "shymbulak", "kolsai", "charyn")}
    assert len(keys) == 4 and city.key not in keys
    # the same square at another altitude is another cell
    assert cell_for(CFG, 43.157, 77.058, 1700).key != cell_for(CFG, 43.157, 77.058, 800).key


def test_a_place_without_altitude_is_read_as_the_city():
    assert cell_for(CFG, *CFG.day.center, None) == city_cell(CFG)


# --- Weather score of a place --------------------------------------------------------------------


def test_the_medeu_rink_wants_the_cold():
    rink = place("rink", 43.157, 77.058, "activity", "outdoor", tags=["rink"], altitude=1700)
    plain = P["medeu"]
    assert place_weather_score(CFG, Condition.frost, rink) == 1.0
    assert place_weather_score(CFG, Condition.frost, plain) == 0.3  # the general table
    assert place_weather_score(CFG, Condition.heat, rink) == 0.0
    assert place_weather_score(CFG, Condition.clear, rink) == 1.0
    assert place_weather_score(CFG, Condition.storm, rink) == 0.0


# --- planner: weather of the place's own cell ----------------------------------------------------


def _cells(**by_place):
    """{cell key of the place: one weather per day}."""
    return {place_cell(CFG, P[k]).key: v for k, v in by_place.items()}


def test_a_filler_is_not_added_on_a_day_that_is_foul_where_it_is():
    t = trip(days=3, styles=frozenset({"nature"}))
    clear = weather("clear", "clear", "clear")
    foul = _cells(shymbulak=weather("rain", "rain", "rain"))
    with_rain = generate_plan(t, ALL, clear, CFG, solver="exact", cell_weather=foul)
    sunny = generate_plan(t, ALL, clear, CFG, solver="exact")
    in_plan = lambda res: {i.place_id for d in res.days for i in d.items}  # noqa: E731
    assert P["shymbulak"].id not in in_plan(with_rain)
    assert P["shymbulak"].id in in_plan(sunny)  # same trip, the city's weather: it is a pick


def test_a_wished_place_stays_even_in_bad_weather():
    t = trip(days=3, wish_place_ids=[P["shymbulak"].id])
    foul = _cells(shymbulak=weather("rain", "rain", "rain"))
    res = generate_plan(t, ALL, weather("clear", "clear", "clear"), CFG, solver="exact",
                        cell_weather=foul)
    assert P["shymbulak"].id in res.fulfilled_places


def test_a_mountain_trip_is_not_put_on_a_storm_day():
    t = trip(days=4, wish_place_ids=[P["kolsai"].id])
    storm_on_2 = _cells(kolsai=weather("clear", "storm", "clear", "clear"))
    res = generate_plan(t, ALL, weather("clear", "clear", "clear", "clear"), CFG, solver="exact",
                        cell_weather=storm_on_2)
    day = next(d for d in res.days if d.is_excursion)
    assert day.index == 2  # day 1 (the second) is stormy there; not the first or last day


def test_a_mountain_trip_with_storm_everywhere_goes_to_did_not_fit_with_a_warning():
    t = trip(days=3, wish_place_ids=[P["charyn"].id])
    storm = _cells(charyn=weather("storm", "storm", "storm"))
    res = generate_plan(t, ALL, weather("clear", "clear", "clear"), CFG, solver="exact",
                        cell_weather=storm)
    assert not any(d.is_excursion for d in res.days)
    assert [(u.ref_id, u.reason) for u in res.unplaced] == [(P["charyn"].id, "bad_weather")]
    assert any(x.code == "excursion_storm" for x in res.warnings)


def test_cell_weather_needs_one_entry_per_day():
    with pytest.raises(ValueError):
        generate_plan(trip(days=3), ALL, weather("clear", "clear", "clear"), CFG,
                      cell_weather=_cells(medeu=weather("clear")))


# --- trigger 1: swap days ------------------------------------------------------------------------


def view(day_id, index, keys, condition, *, baseline=None, **kw) -> DayView:
    cells = kw.pop("cells", {})
    return DayView(
        day_id=day_id, index=index, date=TODAY + timedelta(days=index),
        places=tuple(P[k] for k in keys), city=w(condition), cells=cells, baseline=baseline, **kw,
    )


def test_day_score_is_the_mean_over_the_sights_under_a_given_weather():
    outdoor = view(1, 1, ["panfilov", "republic-sq"], "clear")
    mixed = view(2, 2, ["panfilov", "museum-art"], "rain")
    assert day_score(CFG, outdoor) == 1.0
    assert day_score(CFG, outdoor, mixed) == pytest.approx(0.1)
    assert day_score(CFG, mixed) == pytest.approx((0.1 + 1.0) / 2)
    assert day_score(CFG, view(3, 3, [], "rain")) == 1.0  # an empty day has nothing to protect


def test_a_day_is_judged_by_each_places_own_cell():
    cells = {place_cell(CFG, P["shymbulak"]).key: w("storm")}
    d = view(1, 1, ["shymbulak", "panfilov"], "clear", cells=cells)
    assert day_score(CFG, d) == pytest.approx((0.0 + 1.0) / 2)


def test_tomorrow_getting_much_worse_offers_to_swap_with_the_best_other_day():
    days = [
        view(1, 0, ["museum-art"], "clear"),
        view(2, 1, ["panfilov", "republic-sq"], "rain", baseline=1.0),  # was 1.0, now 0.1
        view(3, 2, ["museum-central", "opera"], "rain"),
        view(4, 3, ["mega"], "clear"),
    ]
    found = swap_candidates(CFG, days, TODAY)
    assert len(found) == 1
    c = found[0]
    assert (c.day_id, c.reason) == (2, "drop")
    assert c.other_id == 4  # it trades with the clear day, not with the other rainy one
    assert c.score_before == 1.0 and c.score_now == pytest.approx(0.1)
    assert c.score_after > c.score_now and c.gain >= CFG.adapt.swap_min_gain


def test_a_small_drop_or_no_baseline_offers_nothing():
    days = [
        view(2, 1, ["panfilov", "museum-art"], "cloudy", baseline=0.9),  # 0.8 now: drop 0.1
        view(3, 2, ["museum-central"], "clear"),
    ]
    assert swap_candidates(CFG, days, TODAY) == []
    days[0] = view(2, 1, ["panfilov"], "rain")  # no baseline yet: nothing to compare with
    assert swap_candidates(CFG, days, TODAY) == []


def test_only_tomorrow_is_checked_for_a_drop():
    days = [
        view(2, 2, ["panfilov"], "rain", baseline=1.0),  # the day after tomorrow
        view(3, 3, ["museum-central"], "rain"),
        view(4, 4, ["republic-sq"], "clear"),
    ]
    assert swap_candidates(CFG, days, TODAY) == []


def test_no_swap_when_it_would_not_help():
    days = [
        view(2, 1, ["panfilov"], "rain", baseline=1.0),
        view(3, 2, ["republic-sq"], "rain"),  # also outdoors, also rain
    ]
    assert swap_candidates(CFG, days, TODAY) == []


def test_days_under_way_and_overnight_trips_never_move():
    days = [
        view(2, 1, ["panfilov"], "rain", baseline=1.0),
        view(3, 2, ["museum-central"], "rain", started=True),  # a point already visited
        view(4, 3, ["opera"], "rain", prev_overnight=True),
    ]
    assert swap_candidates(CFG, days, TODAY) == []
    only = [view(2, 1, ["panfilov"], "rain", baseline=1.0, started=True),
            view(3, 2, ["museum-central"], "rain")]
    assert swap_candidates(CFG, only, TODAY) == []


def test_forecast_is_required_on_both_days():
    days = [
        view(2, 1, ["panfilov"], "rain", baseline=1.0),
        DayView(3, 2, TODAY + timedelta(days=2), (P["museum-central"],), w("clear",
                source="climate")),
    ]
    assert swap_candidates(CFG, days, TODAY) == []


def test_a_mountain_trip_never_lands_on_the_first_or_last_day():
    days = [
        view(10, 0, ["museum-art"], "clear"),
        view(11, 1, ["charyn"], "rain", baseline=1.0, is_excursion=True),
        view(12, 2, ["museum-central"], "rain"),
        view(13, 3, ["panfilov"], "clear"),  # the last day: clear, but not for an excursion
    ]
    assert swap_candidates(CFG, days, TODAY) == []


def test_a_storm_over_the_mountains_offers_a_swap_within_three_days():
    cell = place_cell(CFG, P["kolsai"]).key
    storm = {cell: w("storm")}
    clear = {cell: w("clear")}
    days = [
        view(1, 0, ["museum-art"], "clear"),
        view(2, 1, ["panfilov"], "clear", cells=clear),
        view(3, 2, ["kolsai"], "clear", is_excursion=True, cells=storm),
        view(4, 3, ["museum-central"], "clear"),
    ]
    found = swap_candidates(CFG, days, TODAY)
    assert [(c.day_id, c.other_id, c.reason) for c in found] == [(3, 2, "storm")]
    assert [d.day_id for d in storm_excursions(CFG, days, TODAY)] == [3]
    # too far ahead to trust the forecast
    far = [view(1, 0, ["museum-art"], "clear"),
           view(2, 6, ["kolsai"], "clear", is_excursion=True, cells=storm)]
    assert storm_excursions(CFG, far, TODAY) == []


# --- trigger 2: rain now -------------------------------------------------------------------------


def test_only_an_outdoor_next_point_needs_an_indoor_alternative():
    assert needs_indoor(Condition.rain, P["panfilov"])
    assert needs_indoor(Condition.storm, P["medeu"])
    assert not needs_indoor(Condition.rain, P["museum-art"])
    assert not needs_indoor(Condition.rain, P["ascension"])  # mixed
    assert not needs_indoor(Condition.clear, P["panfilov"])
    assert not needs_indoor(Condition.cloudy, P["panfilov"])


def test_the_radius_is_twenty_minutes_by_taxi():
    r = rain_radius_km(CFG)
    assert 5.0 < r < 6.5


def test_indoor_candidates_are_indoor_close_open_and_free():
    when = datetime(2026, 6, 2, 14, 0)  # Tuesday afternoon
    found = indoor_candidates(CFG, P["panfilov"], ALL, used=set(), when=when)
    assert found
    for p in found:
        assert p.weather_type == "indoor" and not p.is_food
    names = {p.name_en for p in found}
    assert "museum-art" in names and "mega" not in names  # mega is about 8 km away
    # in the plan already, or closed (the art museum is closed on Mondays)
    assert "museum-art" not in {p.name_en for p in indoor_candidates(
        CFG, P["panfilov"], ALL, used={P["museum-art"].id}, when=when)}
    monday = datetime(2026, 6, 1, 14, 0)
    assert "museum-art" not in {p.name_en for p in indoor_candidates(
        CFG, P["panfilov"], ALL, used=set(), when=monday)}


# --- best time -----------------------------------------------------------------------------------


def days_of(*pairs, start=TODAY):
    return [(start + timedelta(days=i), i, w(c)) for i, c in enumerate(pairs)]


def hours(day: date, spec: dict[int, str]) -> list[HourWeather]:
    out = []
    for h in range(7, 22):
        cond = Condition(spec.get(h, "clear"))
        out.append(HourWeather(datetime(day.year, day.month, day.day, h), cond, 20.0, 5.0, 3.0))
    return out


def test_best_day_is_the_clearest_open_day_and_ties_go_to_the_earlier():
    bt = best_time(CFG, P["panfilov"], days_of("rain", "clear", "clear", "cloudy"))
    assert bt.best.index == 1 and bt.best.condition is Condition.clear
    assert len(bt.days) == 4


def test_a_closed_day_is_never_the_best_day():
    # the art museum is closed on Mondays; TODAY is a Monday
    bt = best_time(CFG, P["museum-art"], days_of("clear", "rain"))
    assert [d.index for d in bt.days] == [1]  # indoor + rain scores 1.0, and it is open Tuesday
    assert bt.best.index == 1


def test_best_hours_come_from_the_hourly_forecast():
    d = TODAY + timedelta(days=1)
    rainy_morning = hours(d, {h: "rain" for h in range(8, 13)})
    bt = best_time(CFG, P["panfilov"], days_of("rain", "clear"), rainy_morning)
    assert bt.hours.source == "hourly"
    assert bt.hours.start_min >= 13 * 60  # after the rain
    assert bt.hours.end_min - bt.hours.start_min == 60  # a one hour visit


def test_best_hours_stay_inside_opening_hours():
    d = TODAY + timedelta(days=1)
    bt = best_time(CFG, P["museum-central"], days_of("clear", "clear"), hours(d, {}))
    assert 10 * 60 <= bt.hours.start_min and bt.hours.end_min <= 18 * 60


def test_without_hourly_data_the_hours_are_an_estimate_and_heat_means_early_or_late():
    bt = best_time(CFG, P["panfilov"], days_of("heat"))
    assert bt.hours.source == "estimate"
    start, end = bt.hours.start_min, bt.hours.end_min
    assert (start, end) == CFG.adapt.heat_morning or (start, end) == CFG.adapt.heat_evening
    calm = best_time(CFG, P["panfilov"], days_of("clear"))
    assert calm.hours.source == "estimate" and calm.hours.start_min == CFG.adapt.day_hours[0]


def test_nothing_open_means_no_best_day():
    bt = best_time(CFG, place("never", 43.2, 76.9, "museum", "indoor", hours="Su off; Mo off"),
                   days_of("clear"))
    assert bt.best is None and bt.hours is None and bt.days == ()


# --- safety --------------------------------------------------------------------------------------


def test_mountain_warnings_only_for_mountain_places():
    stormy = w("storm", t_min=-12, wind_ms=15)
    assert safety_warnings(CFG, P["shymbulak"], stormy) == ["storm", "wind", "cold"]
    assert safety_warnings(CFG, P["panfilov"], stormy) == []
    assert safety_warnings(CFG, P["kolsai"], w("rain")) == ["wet"]  # tagged `mountains`
    assert safety_warnings(CFG, P["shymbulak"], w("clear")) == []


# --- parsing hourly and current weather ----------------------------------------------------------


def test_open_meteo_hourly_and_current_blocks_are_parsed():
    payload = {"hourly": {
        "time": ["2026-06-02T09:00", "2026-06-02T10:00", "bad"],
        "weather_code": [0, 63, 0], "temperature_2m": [15.0, 14.0, 0],
        "precipitation_probability": [5, 90, 0], "wind_speed_10m": [2.0, 3.0, 0],
        "wind_gusts_10m": [4.0, 6.0, 0],
    }}
    hs = parse_open_meteo_hourly(payload, CFG)
    assert [h.condition for h in hs] == [Condition.clear, Condition.rain]
    now = parse_open_meteo_current({"current": {
        "time": "2026-06-02T09:15", "temperature_2m": 12.0, "weather_code": 3,
        "precipitation": 0.6, "wind_speed_10m": 2.0, "wind_gusts_10m": 4.0}}, CFG)
    assert now.condition is Condition.rain  # something is falling
    dry = parse_open_meteo_current({"current": {
        "time": "2026-06-02T09:15", "temperature_2m": 12.0, "weather_code": 3,
        "precipitation": 0.0}}, CFG)
    assert dry.condition is Condition.clear
    assert parse_open_meteo_current({}, CFG) is None


# --- swapping days (dayedit) ---------------------------------------------------------------------


def _state(day_id, index, keys, *, excursion=False, **kw):
    from app.domain.trip.dayedit import DayState, ItemState
    from app.domain.trip.types import Point, Reason

    items = [ItemState(P[k].id, "sight", None, False, Reason("popular"),
                       item_id=day_id * 100 + n) for n, k in enumerate(keys)]
    return DayState(day_id=day_id, index=index, date=TODAY + timedelta(days=index),
                    weather=w("clear"), base=Point(43.2389, 76.9455), stay_ref=None,
                    segment="mid", is_excursion=excursion, overnight=False,
                    prev_overnight=kw.pop("prev_overnight", False), items=items, **kw)


def _ctx(days):
    used = {i.place_id for d in days.values() for i in d.items}
    return EditContext(CFG, {p.id: p for p in ALL}, used)


def test_swapping_two_days_trades_what_is_planned_and_marks_both_dirty():
    days = {1: _state(1, 0, ["museum-art"]), 2: _state(2, 1, ["panfilov"]),
            3: _state(3, 2, ["museum-central"])}
    apply_op(days, Op("swap_days", 2, to_day_id=3), _ctx(days))
    assert [i.place_id for i in days[2].items] == [P["museum-central"].id]
    assert [i.place_id for i in days[3].items] == [P["panfilov"].id]
    assert days[2].structural and days[3].structural and not days[1].structural
    assert days[2].date != days[3].date  # each keeps its own date and weather


def test_a_swap_moves_the_mountain_trip_flag_with_the_trip():
    days = {1: _state(1, 0, ["museum-art"]), 2: _state(2, 1, ["charyn"], excursion=True),
            3: _state(3, 2, ["panfilov"]), 4: _state(4, 3, ["museum-central"])}
    apply_op(days, Op("swap_days", 2, to_day_id=3), _ctx(days))
    assert days[3].is_excursion and not days[2].is_excursion


@pytest.mark.parametrize("target", [1, 4])
def test_a_swap_cannot_put_a_mountain_trip_on_the_first_or_last_day(target):
    days = {1: _state(1, 0, ["museum-art"]), 2: _state(2, 1, ["charyn"], excursion=True),
            3: _state(3, 2, ["panfilov"]), 4: _state(4, 3, ["museum-central"])}
    with pytest.raises(EditError) as err:
        apply_op(days, Op("swap_days", 2, to_day_id=target), _ctx(days))
    assert err.value.code == "excursion_locked"


def test_a_day_under_way_or_after_a_night_away_is_not_swapped():
    days = {1: _state(1, 0, ["museum-art"]), 2: _state(2, 1, ["panfilov"])}
    days[1].items[0].status = "visited"
    with pytest.raises(EditError) as err:
        apply_op(days, Op("swap_days", 2, to_day_id=1), _ctx(days))
    assert err.value.code == "item_done"
    days = {1: _state(1, 0, ["museum-art"]), 2: _state(2, 1, ["panfilov"], prev_overnight=True)}
    with pytest.raises(EditError) as err:
        apply_op(days, Op("swap_days", 1, to_day_id=2), _ctx(days))
    assert err.value.code == "swap_not_allowed"


def test_a_day_cannot_be_swapped_with_itself_or_an_unknown_day():
    days = {1: _state(1, 0, ["museum-art"]), 2: _state(2, 1, ["panfilov"])}
    for to in (1, 99, None):
        with pytest.raises(EditError):
            apply_op(days, Op("swap_days", 1, to_day_id=to), _ctx(days))
