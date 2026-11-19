"""Directions: estimates without a network, real answers through fake routers, Valhalla parsing,
and the tour / transfer / taxi choice for far places."""

import pytest
from trip_fixtures import CFG

from app.domain.directions import (
    DirectionsPlanner,
    RoadRoute,
    Step,
    TransitRoute,
    decode_polyline6,
    parse_valhalla,
    thin,
)
from app.domain.trip.types import Point

CENTER = Point(43.2389, 76.9455)
NEAR = Point(43.2420, 76.9500)  # about half a kilometre
ACROSS = Point(43.2030, 76.8930)  # across the city, ~6 km
CHARYN = Point(43.355, 79.080)


class FakeRoad:
    def __init__(self, minutes=11.0, distance_m=1234.0):
        self.calls = []
        self.minutes, self.distance_m = minutes, distance_m

    def route(self, profile, a, b):
        self.calls.append(profile)
        return RoadRoute(self.minutes, self.distance_m, [a, Point(43.24, 76.95), b])


class DownRoad:
    def route(self, profile, a, b):
        return None


class FakeTransit:
    def __init__(self, route):
        self.r = route

    def route(self, a, b, depart):
        return self.r


def planner(**kw):
    return DirectionsPlanner(CFG, **kw)


# -- walking and driving ---------------------------------------------------------------------------


def test_walk_without_osrm_is_an_estimate():
    r = planner().plan(CENTER, NEAR, "walk")
    assert r.mode == "walk" and r.estimated and r.source == "estimate"
    assert r.cost_kzt == 0 and r.minutes >= 1 and r.steps[0].kind == "walk"


def test_walk_with_osrm_uses_its_time_and_path():
    road = FakeRoad(minutes=11, distance_m=900)
    r = planner(road=road).plan(CENTER, NEAR, "walk")
    assert road.calls == ["foot"]
    assert (r.minutes, r.distance_m, r.estimated, r.source) == (11, 900, False, "osrm")
    assert len(r.path) == 3


def test_osrm_down_falls_back_to_an_estimate():
    r = planner(road=DownRoad()).plan(CENTER, NEAR, "walk")
    assert r.estimated and r.source == "estimate"


def test_taxi_costs_follow_the_fare_formula_and_overhead_is_added():
    road = FakeRoad(minutes=10, distance_m=5000)
    r = planner(road=road).plan(CENTER, ACROSS, "taxi")
    c = CFG.travel.costs
    assert road.calls == ["car"]
    assert r.cost_kzt == round(c.taxi_base_kzt + c.taxi_per_km_kzt * 5, -1)
    assert r.minutes == 10 + CFG.travel.overhead_min["taxi"]


def test_car_is_cheaper_than_taxi():
    taxi = planner().plan(CENTER, ACROSS, "taxi")
    car = planner().plan(CENTER, ACROSS, "car")
    assert car.cost_kzt < taxi.cost_kzt


def test_same_point_is_zero():
    r = planner().plan(CENTER, CENTER, "walk")
    assert r.minutes == 0 and r.distance_m == 0


def test_unknown_mode_is_an_error():
    with pytest.raises(ValueError):
        planner().plan(CENTER, NEAR, "teleport")


# -- public transport ------------------------------------------------------------------------------


def test_transit_estimate_has_walk_ride_walk_and_no_invented_line():
    r = planner().plan(CENTER, ACROSS, "transit")
    assert r.estimated and r.source == "estimate" and r.mode == "transit"
    assert [s.kind for s in r.steps] == ["walk", "ride", "walk"]
    assert all(s.line is None and s.from_stop is None for s in r.steps)
    assert r.cost_kzt == CFG.travel.costs.transit_fare_kzt
    assert sum(s.minutes for s in r.steps) == r.minutes


def test_transit_with_a_router_is_not_an_estimate():
    route = TransitRoute(
        minutes=27, distance_m=6100, fare_kzt=100, path=[CENTER, ACROSS],
        steps=[
            Step("walk", 4, 300),
            Step("ride", 19, 5500, line="12", from_stop="Abay", to_stop="Mega", stops=8),
            Step("walk", 4, 300),
        ],
    )
    r = planner(transit=FakeTransit(route)).plan(CENTER, ACROSS, "transit")
    assert not r.estimated and r.source == "valhalla" and r.minutes == 27
    assert r.steps[1].line == "12" and r.steps[1].stops == 8


def test_router_without_an_answer_falls_back_to_the_estimate():
    r = planner(transit=FakeTransit(None)).plan(CENTER, ACROSS, "transit")
    assert r.estimated and r.source == "estimate"


def test_too_far_for_a_city_bus_gives_options_and_a_taxi_route():
    r = planner().plan(CENTER, CHARYN, "transit")
    assert r.advice == "no_transit" and r.mode == "taxi"
    assert {o.mode for o in r.options} == {"transfer", "taxi", "car"}


def test_day_trip_place_never_gets_a_bus_even_when_close():
    r = planner().plan(CENTER, ACROSS, "transit", far=True)
    assert r.advice == "no_transit"


def test_far_options_price_the_tour_by_segment():
    mid = planner(segment="mid").plan(CENTER, CHARYN, "taxi")
    premium = planner(segment="premium").plan(CENTER, CHARYN, "taxi")
    price = {o.mode: o.cost_kzt for o in mid.options}
    assert price["transfer"] == CFG.travel.excursion_transport_kzt["mid"]
    assert {o.mode: o.cost_kzt for o in premium.options}["transfer"] == (
        CFG.travel.excursion_transport_kzt["premium"]
    )
    assert price["taxi"] > price["car"]


def test_no_options_for_a_short_hop():
    assert planner().plan(CENTER, NEAR, "taxi").options == []


# -- Valhalla --------------------------------------------------------------------------------------


def encode6(points):
    out, plat, plon = [], 0, 0
    for lat, lon in points:
        for cur, prev in ((round(lat * 1e6), plat), (round(lon * 1e6), plon)):
            d = cur - prev
            d = ~(d << 1) if d < 0 else d << 1
            while d >= 0x20:
                out.append(chr((0x20 | (d & 0x1F)) + 63))
                d >>= 5
            out.append(chr(d + 63))
        plat, plon = round(lat * 1e6), round(lon * 1e6)
    return "".join(out)


def valhalla_answer(*, with_ride=True):
    maneuvers = [
        {"type": 33, "travel_mode": "pedestrian", "time": 180, "length": 0.25},
        {"type": 34, "travel_mode": "pedestrian", "time": 60, "length": 0.05},
    ]
    if with_ride:
        maneuvers.append({
            "type": 30, "travel_mode": "transit", "time": 1020, "length": 5.2,
            "transit_info": {
                "short_name": "92", "long_name": "Rayimbek", "headsign": "Mega",
                "transit_stops": [{"name": "Abay"}, {"name": "Seifullin"}, {"name": "Mega"}],
            },
        })
    maneuvers.append({"type": 35, "travel_mode": "pedestrian", "time": 120, "length": 0.15})
    return {"trip": {
        "summary": {"time": 1500, "length": 5.7},
        "legs": [{"maneuvers": maneuvers, "shape": encode6([(43.2389, 76.9455), (43.23, 76.92)])}],
    }}


def test_polyline_round_trip():
    pts = [(43.2389, 76.9455), (43.23, 76.92), (43.2, 76.89)]
    got = decode_polyline6(encode6(pts))
    assert [(round(p.lat, 4), round(p.lon, 4)) for p in got] == pts


def test_parse_valhalla_reads_line_stops_and_merges_walks():
    route = parse_valhalla(valhalla_answer(), CFG)
    assert route is not None and route.minutes == 25 and route.distance_m == 5700
    kinds = [s.kind for s in route.steps]
    assert kinds == ["walk", "ride", "walk"]
    ride = route.steps[1]
    assert (ride.line, ride.from_stop, ride.to_stop, ride.stops, ride.headsign) == (
        "92", "Abay", "Mega", 2, "Mega")
    assert route.steps[0].minutes == 4  # 180 s + 60 s merged
    assert route.fare_kzt == CFG.travel.costs.transit_fare_kzt
    assert len(route.path) == 2


def test_a_walk_only_answer_is_not_a_transit_route():
    assert parse_valhalla(valhalla_answer(with_ride=False), CFG) is None
    assert parse_valhalla({"error": "no path"}, CFG) is None
    assert parse_valhalla({"trip": {"legs": []}}, CFG) is None


# -- path ------------------------------------------------------------------------------


def test_thin_keeps_ends_and_caps_the_size():
    pts = [Point(43 + i / 1000, 77) for i in range(500)]
    out = thin(pts, 50)
    assert len(out) <= 50 and out[0] == pts[0] and out[-1] == pts[-1]
    assert thin(pts[:10], 50) == pts[:10]
