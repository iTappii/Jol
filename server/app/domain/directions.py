"""Getting from A to B (SSOT §7, "Как добраться").

Pure logic; the HTTP clients for OSRM and Valhalla live in `app/services/routing.py` and are
plugged in through the two small protocols below, so everything here runs in tests without a
network.

What the answer contains depends on what is available:

* walking and driving: real road distance and time from OSRM, else straight line x detour factor;
* public transport: Valhalla (multimodal) when it is configured and knows the area — that gives
  route numbers, stops and transfers, and is the place where GTFS data arrives later with no
  change here. Without it we only *estimate*: walk to a stop, a ride, walk on — never an invented
  route number — and the answer says `estimated`;
* far places (a day trip, or beyond what a city bus serves): the choice is a tour / shared
  transfer, a taxi or a car, with a price and time for each.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from app.domain.trip.config import RouteConfig
from app.domain.trip.travel import Travel
from app.domain.trip.types import Mode, Point

CHOOSABLE = ("walk", "transit", "taxi", "car")


@dataclass(frozen=True)
class Step:
    kind: str  # walk | ride | drive | transfer
    minutes: int
    distance_m: int
    line: str | None = None  # route number or name, only when the router really knows it
    from_stop: str | None = None
    to_stop: str | None = None
    stops: int | None = None  # number of stops on the ride
    headsign: str | None = None


@dataclass(frozen=True)
class Option:
    """One way to get to a place that has no regular city transport."""

    mode: str  # transfer | taxi | car
    minutes: int
    cost_kzt: int


@dataclass
class RouteResult:
    mode: str
    minutes: int
    distance_m: int
    cost_kzt: int
    estimated: bool  # True unless the time comes from a router that knows the real network
    source: str  # osrm | valhalla | estimate
    steps: list[Step]
    path: list[Point]
    options: list[Option] = field(default_factory=list)
    #: "no_transit": the places are too far apart for city transport; `mode` is then the
    #: alternative that is shown, `options` lists the rest.
    advice: str | None = None


@dataclass(frozen=True)
class RoadRoute:
    minutes: float
    distance_m: float
    path: list[Point]


@dataclass(frozen=True)
class TransitRoute:
    minutes: int
    distance_m: int
    steps: list[Step]
    path: list[Point]
    fare_kzt: int | None = None


class RoadRouter(Protocol):
    def route(self, profile: str, a: Point, b: Point) -> RoadRoute | None:
        """`profile` is "car" or "foot". None = no answer (down, no road)."""
        ...


class TransitRouter(Protocol):
    def route(self, a: Point, b: Point, depart: datetime | None) -> TransitRoute | None: ...


# --- geometry -------------------------------------------------------------------------------------


def thin(points: list[Point], limit: int) -> list[Point]:
    """At most `limit` points, always keeping the first and the last."""
    if limit < 2 or len(points) <= limit:
        return points
    step = (len(points) - 1) / (limit - 1)
    out: list[Point] = []
    for i in range(limit):
        point = points[round(i * step)]
        if not out or point != out[-1]:
            out.append(point)
    return out


def decode_polyline6(encoded: str) -> list[Point]:
    """Valhalla's encoded polyline (precision 6)."""
    points: list[Point] = []
    lat = lon = index = 0
    while index < len(encoded):
        for axis in (0, 1):
            shift = result = 0
            while True:
                b = ord(encoded[index]) - 63
                index += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            delta = ~(result >> 1) if result & 1 else result >> 1
            if axis == 0:
                lat += delta
            else:
                lon += delta
        points.append(Point(lat / 1e6, lon / 1e6))
    return points


def parse_valhalla(data: dict, cfg: RouteConfig) -> TransitRoute | None:
    """Reads a Valhalla `/route` answer for `costing: multimodal`.

    None when it is not a public-transport route (no ride in it): Valhalla then answers with a
    walk, which would be wrong to present as "the bus"."""
    try:
        trip = data["trip"]
        leg = trip["legs"][0]
        maneuvers = leg["maneuvers"]
    except (KeyError, IndexError, TypeError):
        return None
    steps: list[Step] = []
    for m in maneuvers:
        minutes = round(float(m.get("time", 0)) / 60)
        dist = round(float(m.get("length", 0)) * 1000)  # request asks for kilometers
        mode = m.get("travel_mode")
        if mode == "transit":
            info = m.get("transit_info") or {}
            stops = info.get("transit_stops") or []
            steps.append(Step(
                kind="ride", minutes=max(minutes, 1), distance_m=dist,
                line=info.get("short_name") or info.get("long_name") or None,
                from_stop=stops[0].get("name") if stops else None,
                to_stop=stops[-1].get("name") if stops else None,
                stops=max(len(stops) - 1, 0) or None,
                headsign=info.get("headsign") or None,
            ))
        elif mode == "pedestrian" and (minutes or dist):
            if steps and steps[-1].kind == "walk":  # connection maneuvers split one walk
                prev = steps.pop()
                steps.append(Step("walk", prev.minutes + minutes, prev.distance_m + dist))
            else:
                steps.append(Step("walk", minutes, dist))
    rides = [s for s in steps if s.kind == "ride"]
    if not rides:
        return None
    summary = trip.get("summary") or {}
    total = round(float(summary.get("time", sum(s.minutes for s in steps) * 60)) / 60)
    length = round(float(summary.get("length", 0)) * 1000) or sum(s.distance_m for s in steps)
    try:
        path = thin(decode_polyline6(leg.get("shape", "")), cfg.directions.path_max_points)
    except (IndexError, ValueError):
        path = []
    return TransitRoute(
        minutes=max(total, 1), distance_m=length, steps=steps, path=path,
        fare_kzt=cfg.travel.costs.transit_fare_kzt * len(rides),
    )


# --- the planner ----------------------------------------------------------------------------------


class DirectionsPlanner:
    def __init__(
        self,
        cfg: RouteConfig,
        *,
        segment: str = "mid",
        road: RoadRouter | None = None,
        transit: TransitRouter | None = None,
    ) -> None:
        self.cfg = cfg
        self.road = road
        self.transit = transit
        self.travel = Travel(cfg, segment, "walk_transit")
        self.segment = segment

    # -- public ----------------------------------------------------------------------------------

    def plan(
        self,
        a: Point,
        b: Point,
        mode: str,
        *,
        far: bool = False,
        depart: datetime | None = None,
    ) -> RouteResult:
        """`far`: the destination is a day trip. Such places have no city transport whatever
        the distance, and get the tour / transfer / taxi choice."""
        if mode not in CHOOSABLE:
            raise ValueError(f"unknown mode {mode}")
        km = self.travel.metrics.road_km(a, b)
        too_far = far or km > self.cfg.directions.transit_max_km
        options = self._options(a, b, km) if far or km > self.cfg.travel.transfer_min_km else []

        if mode == "transit" and too_far:
            alt = self._drive(a, b, "taxi")
            alt.advice, alt.options = "no_transit", options or self._options(a, b, km)
            return alt
        if mode == "transit":
            return self._transit(a, b, depart)
        if mode == "walk":
            return self._walk(a, b, options)
        route = self._drive(a, b, mode)
        route.options = options
        return route

    # -- modes -----------------------------------------------------------------------------------

    def _walk(self, a: Point, b: Point, options: list[Option]) -> RouteResult:
        real = self.road.route("foot", a, b) if self.road else None
        if real is not None:
            dist, path = round(real.distance_m), real.path
            minutes, source, estimated = round(real.minutes), "osrm", False
        else:
            leg = self.travel.leg(a, b, mode=Mode.walk)
            dist, path = leg.distance_m, [a, b]
            minutes, source, estimated = leg.minutes, "estimate", True
        minutes = max(minutes, 1) if dist else 0
        return RouteResult(
            "walk", minutes, dist, 0, estimated, source,
            [Step("walk", minutes, dist)], self._path(path), options,
        )

    def _drive(self, a: Point, b: Point, mode: str) -> RouteResult:
        enum = Mode(mode)
        real = self.road.route("car", a, b) if self.road else None
        if real is not None:
            km, dist, path = real.distance_m / 1000, round(real.distance_m), real.path
            overhead = self.cfg.travel.overhead_min[mode]
            minutes = max(1, round(real.minutes + overhead)) if km > 0.01 else 0
            source, estimated = "osrm", False
        else:
            km = self.travel.metrics.road_km(a, b)
            leg = self.travel.leg(a, b, mode=enum)
            dist, path, minutes = leg.distance_m, [a, b], leg.minutes
            source, estimated = "estimate", True
        return RouteResult(
            mode, minutes, dist, self.travel.cost(enum, km), estimated, source,
            [Step("drive", minutes, dist)], self._path(path),
        )

    def _transit(self, a: Point, b: Point, depart: datetime | None) -> RouteResult:
        real = self.transit.route(a, b, depart) if self.transit else None
        if real is not None:
            return RouteResult(
                "transit", real.minutes, real.distance_m,
                real.fare_kzt if real.fare_kzt is not None
                else self.cfg.travel.costs.transit_fare_kzt,
                False, "valhalla", real.steps, self._path(real.path),
            )
        return self._estimate_transit(a, b)

    def _estimate_transit(self, a: Point, b: Point) -> RouteResult:
        """No network data: walk to a stop, wait, ride, walk on. Stops and numbers are unknown,
        so none are shown."""
        d = self.cfg.directions
        km = self.travel.metrics.road_km(a, b)
        walk_speed = self.cfg.travel.speeds_kmh["walk"]
        walk_each = max(1, round(d.stop_walk_m / 1000 / walk_speed * 60))
        total = self.travel.minutes(Mode.transit, a, b) + 2 * walk_each + d.transit_wait_min
        ride = max(1, total - 2 * walk_each)
        steps = [
            Step("walk", walk_each, d.stop_walk_m),
            Step("ride", ride, max(round(km * 1000) - 2 * d.stop_walk_m, 0)),
            Step("walk", walk_each, d.stop_walk_m),
        ]
        return RouteResult(
            "transit", total, round(km * 1000), self.cfg.travel.costs.transit_fare_kzt,
            True, "estimate", steps, [a, b],
        )

    # -- far places ------------------------------------------------------------------------------

    def _options(self, a: Point, b: Point, km: float) -> list[Option]:
        """Tour / shared transfer, taxi, own car: price and time of each (SSOT §7)."""
        t = self.cfg.travel
        out = [
            Option(
                "transfer",
                self.travel.minutes(Mode.transfer, a, b),
                t.excursion_transport_kzt[self.segment],
            )
        ]
        for mode in (Mode.taxi, Mode.car):
            out.append(Option(mode.value, self.travel.minutes(mode, a, b),
                              self.travel.cost(mode, km)))
        return out

    def _path(self, points: list[Point]) -> list[Point]:
        return thin(points, self.cfg.directions.path_max_points)
