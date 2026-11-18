import time
from datetime import date

import pytest
from trip_fixtures import CFG, almaty, climate_days, trip, weather

from app.domain.trip.planner import generate_plan
from app.domain.trip.types import Mode

P = almaty()
ALL = list(P.values())
ID = {p.id: k for k, p in P.items()}


def run(t, places=ALL, w=None, **kw):
    w = w or weather(*["clear"] * t.days)
    return generate_plan(t, places, w, CFG, solver="exact", **kw)


def names(day):
    return [ID[i.place_id] for i in day.items]


def where(res, key):
    for d in res.days:
        if P[key].id in {i.place_id for i in d.items}:
            return d.index
    return None


def sights(day):
    return [i for i in day.items if i.kind == "sight"]


# -- shape of a day -------------------------------------------------------------------------------


def test_calm_days_have_three_or_four_sights_and_two_meals():
    res = run(trip(days=4))
    for d in res.days:
        assert 3 <= len(sights(d)) <= 4
        assert sorted(i.meal for i in d.items if i.kind == "meal") == ["dinner", "lunch"]


def test_active_pace_is_five_to_six():
    res = run(trip(days=2, pace="active"))
    for d in res.days:
        assert 5 <= len(sights(d)) <= 6


def test_no_place_is_used_twice():
    res = run(trip(days=7, pace="active"))
    ids = [i.place_id for d in res.days for i in d.items]
    assert len(ids) == len(set(ids))


def test_items_are_in_time_order_and_inside_the_day():
    res = run(trip(days=3))
    for d in res.days:
        starts = [i.start_min for i in d.items]
        assert starts == sorted(starts)
        for a, b in zip(d.items, d.items[1:], strict=False):
            assert a.start_min + a.duration_min + a.leg_to_next.minutes <= b.start_min
        last = d.items[-1]
        assert last.start_min + last.duration_min + last.leg_to_next.minutes <= CFG.day.end_minute
        assert d.items[0].start_min >= CFG.day.start_minute + d.depart_leg.minutes


def test_lunch_and_dinner_land_in_meal_windows():
    res = run(trip(days=3))
    for d in res.days:
        for i in d.items:
            if i.meal == "lunch":
                assert 720 <= i.start_min <= 840
            if i.meal == "dinner":
                assert 1080 <= i.start_min <= 1230


def test_places_are_open_when_visited():
    res = run(trip(days=7, pace="active"))
    for d in res.days:
        for i in d.items:
            p = next(x for x in ALL if x.id == i.place_id)
            if p.hours is None:
                continue
            ok = any(iv.start <= i.start_min and i.start_min + i.duration_min <= iv.end
                     for iv in p.hours[d.date.weekday()])
            assert ok, (ID[p.id], d.date, i.start_min)


def test_museum_closed_on_monday_is_not_visited_on_monday():
    # 2026-06-01 is a Monday; museum-art is closed Mondays
    res = run(trip(days=3, start_date=date(2026, 6, 1), pace="active"))
    day = where(res, "museum-art")
    assert day in (1, 2, None)


# -- weather --------------------------------------------------------------------------------------


def test_outdoor_goes_to_the_clear_day_and_indoor_to_the_rainy_day():
    t = trip(days=2, wish_place_ids=[P["medeu"].id, P["museum-central"].id])
    res = run(t, w=weather("rain", "clear"))
    assert where(res, "medeu") == 1
    assert where(res, "museum-central") == 0
    res = run(t, w=weather("clear", "rain"))
    assert where(res, "medeu") == 0 and where(res, "museum-central") == 1


def test_rainy_day_fills_with_indoor_places():
    res = run(trip(days=2), w=weather("rain", "clear"))
    rainy = [P_ for P_ in sights(res.days[0])]
    types = [next(x for x in ALL if x.id == i.place_id).weather_type for i in rainy]
    assert types.count("indoor") >= types.count("outdoor")
    assert res.days[0].theme in ("rainy", "history", "city", "mixed")


def test_storm_keeps_outdoor_places_off_the_day_when_alternatives_exist():
    res = run(trip(days=2), w=weather("storm", "clear"))
    for i in sights(res.days[0]):
        p = next(x for x in ALL if x.id == i.place_id)
        assert p.weather_type != "outdoor"


def test_weather_snapshot_is_kept_on_the_day():
    res = run(trip(days=2), w=weather("rain", "clear"))
    assert res.days[0].weather.condition.value == "rain"


# -- wishes ---------------------------------------------------------------------------------------


def test_every_wish_is_planned_or_reported():
    wishes = [P[k].id for k in ("medeu", "kok-tobe", "opera", "museum-art", "big-lake",
                                "shymbulak", "mega", "green-bazaar")]
    t = trip(days=3, wish_place_ids=wishes, wish_dish_ids=[1, 2, 3, 4, 99])
    res = run(t)
    unplaced = {(u.kind, u.ref_id) for u in res.unplaced}
    for pid in wishes:
        planned = any(i.place_id == pid for d in res.days for i in d.items)
        assert planned or ("place", pid) in unplaced
    for dish in (1, 2, 3, 4, 99):
        planned = dish in res.fulfilled_dishes
        assert planned or ("dish", dish) in unplaced
    assert ("dish", 99) in unplaced  # nobody serves it
    assert {u.reason for u in res.unplaced if u.ref_id == 99} == {"no_place_for_dish"}


def test_wished_place_carries_a_wish_reason_and_is_mandatory():
    res = run(trip(days=3, wish_place_ids=[P["opera"].id]))
    item = next(i for d in res.days for i in d.items if i.place_id == P["opera"].id)
    assert item.mandatory and item.reason.code == "wish"
    assert P["opera"].id in res.fulfilled_places


def test_dish_wish_picks_a_restaurant_that_serves_it():
    res = run(trip(days=3, wish_dish_ids=[3]))  # lagman: only lagman-cafe
    meal = next(i for d in res.days for i in d.items if i.place_id == P["lagman-cafe"].id)
    assert meal.reason.code == "dish" and meal.reason.params == {"dish_id": 3}
    assert 3 in res.fulfilled_dishes


def test_dish_prefers_the_tourists_segment():
    eco = run(trip(days=3, segment="economy", wish_dish_ids=[2]))
    assert where(eco, "plov-house") is not None and where(eco, "navat") is None or \
        where(eco, "plov-house") is not None
    mid = run(trip(days=3, segment="mid", wish_dish_ids=[2]))
    assert where(mid, "navat") is not None


def test_dish_served_by_a_planned_restaurant_is_not_added_twice():
    t = trip(days=3, wish_place_ids=[P["navat"].id], wish_dish_ids=[1, 2])
    res = run(t)
    assert {1, 2} <= res.fulfilled_dishes
    assert sum(i.place_id == P["navat"].id for d in res.days for i in d.items) == 1


def test_dinner_only_restaurant_gets_dinner():
    res = run(trip(days=3, wish_dish_ids=[4]))
    item = next(i for d in res.days for i in d.items if i.place_id == P["evening-grill"].id)
    assert item.meal == "dinner"


def test_overflowing_wishes_are_reported_not_silently_dropped():
    many = [p.id for p in ALL if not p.is_food and not p.is_day_trip]
    res = run(trip(days=1, wish_place_ids=many))
    planned = {i.place_id for d in res.days for i in d.items}
    reported = {u.ref_id for u in res.unplaced if u.kind == "place"}
    assert set(many) == (planned & set(many)) | reported
    assert reported, "one day cannot hold every place"
    assert len(sights(res.days[0])) <= CFG.day.hard_cap_sights


def test_unknown_wished_place_is_reported():
    res = run(trip(days=2, wish_place_ids=[424242]))
    assert ("place", 424242) in {(u.kind, u.ref_id) for u in res.unplaced}


# -- excursions -----------------------------------------------------------------------------------


def test_excursion_takes_a_middle_day_and_nothing_else_far():
    t = trip(days=4, wish_place_ids=[P["charyn"].id])
    res = run(t, w=weather("clear", "clear", "clear", "clear"))
    day = where(res, "charyn")
    assert day in (1, 2)
    d = res.days[day]
    assert d.is_excursion and d.theme == "excursion"
    assert len(sights(d)) <= 2
    modes = {i.leg_to_next.mode for i in d.items if i.leg_to_next} | {d.depart_leg.mode}
    assert Mode.transfer in modes
    assert d.transport_kzt == CFG.travel.excursion_transport_kzt["mid"]


def test_excursion_goes_to_the_better_weather_middle_day():
    t = trip(days=4, wish_place_ids=[P["charyn"].id])
    res = run(t, w=weather("clear", "rain", "clear", "clear"))
    assert where(res, "charyn") == 2


def test_excursion_not_possible_in_a_two_day_trip():
    res = run(trip(days=2, wish_place_ids=[P["charyn"].id]))
    assert where(res, "charyn") is None
    assert [(u.ref_id, u.reason) for u in res.unplaced] == [(P["charyn"].id, "trip_too_short")]


def test_two_excursions_need_two_middle_days():
    t = trip(days=4, wish_place_ids=[P["charyn"].id, P["kolsai"].id])
    res = run(t)
    days = {where(res, "charyn"), where(res, "kolsai")}
    assert days == {1, 2}


def test_far_overnight_excursion_is_flagged_and_priced():
    t = trip(days=5, wish_place_ids=[P["kolsai"].id])
    res = run(t)
    day = res.days[where(res, "kolsai")]
    assert day.overnight and day.lodging_kzt == CFG.travel.guesthouse_night_kzt["mid"]
    assert any(w.code == "overnight_needed" for w in res.warnings)
    nxt = res.days[day.index + 1]
    assert nxt.items[0].start_min >= CFG.day.excursion.next_day_start_minute


# -- budget and costs -----------------------------------------------------------------------------


def test_costs_add_up():
    res = run(trip(days=3, segment="mid"))
    for d in res.days:
        entry = sum(i.cost_kzt for i in d.items if i.kind == "sight")
        meals = sum(i.cost_kzt for i in d.items if i.kind == "meal")
        missing = CFG.day.max_meals - sum(i.kind == "meal" for i in d.items)
        assert d.entry_kzt == entry
        assert d.food_kzt == meals + missing * CFG.food.default_check_kzt["mid"]
        legs = d.depart_leg.cost_kzt + sum(i.leg_to_next.cost_kzt for i in d.items)
        assert d.transport_kzt == legs
        assert d.spend_kzt == d.entry_kzt + d.food_kzt + d.transport_kzt


def test_economy_walks_short_hops_and_takes_transit_for_long_ones():
    res = run(trip(days=3, segment="economy"))
    modes = {i.leg_to_next.mode for d in res.days for i in d.items}
    assert modes <= {Mode.walk, Mode.transit}


def test_premium_rides_taxis_and_own_car_overrides():
    premium = run(trip(days=3, segment="premium"))
    assert Mode.taxi in {i.leg_to_next.mode for d in premium.days for i in d.items}
    car = run(trip(days=3, segment="premium", transport="own_car"))
    assert {i.leg_to_next.mode for d in car.days for i in d.items} <= {Mode.car}


def test_over_budget_is_warned_when_more_than_15_percent_over():
    res = run(trip(days=3, daily_budget_kzt=5_000))
    assert any(w.code == "day_over_budget" for w in res.warnings)
    assert any(w.code == "trip_over_budget" for w in res.warnings)
    rich = run(trip(days=3, daily_budget_kzt=500_000))
    assert not [w for w in rich.warnings if "over_budget" in w.code]


def test_lodging_cost_per_night_and_none_on_departure_day():
    from app.domain.trip.types import Point, StayInfo
    stay = StayInfo(Point(43.24, 76.95), 12_000, ref=7)
    res = run(trip(days=3, stays=[stay]))
    assert [d.lodging_kzt for d in res.days] == [12_000, 12_000, 0]
    assert {d.stay_ref for d in res.days} == {7}
    assert res.days[0].base == stay.point


def test_two_stays_with_different_prices():
    from app.domain.trip.types import Point, StayInfo
    a = StayInfo(Point(43.24, 76.95), 10_000, first_night=0, last_night=1, ref=1)
    b = StayInfo(Point(43.20, 76.90), 25_000, first_night=2, ref=2)
    res = run(trip(days=5, stays=[a, b]))
    assert [d.lodging_kzt for d in res.days] == [10_000, 10_000, 25_000, 25_000, 0]
    assert [d.stay_ref for d in res.days] == [1, 1, 2, 2, 2]


def test_no_lodging_starts_from_the_city_centre():
    res = run(trip(days=2))
    assert (res.days[0].base.lat, res.days[0].base.lon) == tuple(CFG.day.center)
    assert all(d.lodging_kzt == 0 for d in res.days)


# -- alternatives, dates, edge cases --------------------------------------------------------------


def test_meals_get_alternatives_in_other_segments():
    res = run(trip(days=3, segment="mid"))
    segs = {a.segment for d in res.days for i in d.items for a in i.alternatives}
    assert segs <= {"economy", "premium"} and segs
    for d in res.days:
        for i in d.items:
            assert i.place_id not in {a.place_id for a in i.alternatives}


def test_unknown_dates_still_produce_a_plan():
    res = run(trip(days=3, start_date=None), w=climate_days(6, 3))
    assert all(d.date is None for d in res.days)
    assert all(len(sights(d)) >= 3 for d in res.days)


def test_single_day_trip():
    res = run(trip(days=1))
    assert len(res.days) == 1 and 3 <= len(sights(res.days[0])) <= 4


def test_empty_place_list_gives_empty_days_and_no_crash():
    res = run(trip(days=2), places=[])
    assert all(not d.items for d in res.days)


def test_top_almaty_without_preferences_prefers_top_rated_places():
    res = run(trip(days=2, segment="mid"))
    chosen = {ID[i.place_id] for d in res.days for i in sights(d)}
    assert {"medeu", "kok-tobe"} & chosen


def test_styles_steer_the_plan():
    history = run(trip(days=2, styles=frozenset({"history"})))
    nature = run(trip(days=2, styles=frozenset({"nature"})))

    def count(res, tags):
        return sum(bool(set(next(x for x in ALL if x.id == i.place_id).tags) & tags)
                   for d in res.days for i in sights(d))

    assert count(history, {"history", "culture", "religion"}) > count(
        nature, {"history", "culture", "religion"})
    assert count(nature, {"nature", "mountains", "views"}) > count(
        history, {"nature", "mountains", "views"})


def test_quiet_mode_keeps_default_weights_until_crowd_data_exists():
    base = run(trip(days=2))
    quiet = run(trip(days=2, quiet=True))
    assert [names(d) for d in base.days] == [names(d) for d in quiet.days]


def test_generation_is_deterministic():
    t = trip(days=5, pace="active", wish_place_ids=[P["medeu"].id], wish_dish_ids=[2])
    a, b = run(t), run(t)
    assert [names(d) for d in a.days] == [names(d) for d in b.days]


def test_validation():
    with pytest.raises(ValueError):
        generate_plan(trip(days=3), ALL, weather("clear"), CFG)
    with pytest.raises(ValueError):
        generate_plan(trip(days=1, pace="warp"), ALL, weather("clear"), CFG)


def test_fourteen_active_days_are_fast():
    t = trip(days=14, pace="active", wish_place_ids=[P["charyn"].id, P["medeu"].id],
             wish_dish_ids=[1, 2, 3])
    started = time.perf_counter()
    res = run(t, w=climate_days(6, 14))
    assert time.perf_counter() - started < 10
    assert len(res.days) == 14
