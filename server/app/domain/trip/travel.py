"""Distances, travel time, mode choice and fares for one leg.

`HaversineTravel` needs nothing but coordinates (straight line x detour factor, then per-mode
speed). `OsrmTravel` (app/services/osrm.py) overrides walking and driving durations with real road
data from OSRM; transit stays an estimate until GTFS arrives (phase 3).
"""

import math
from typing import Protocol

from app.domain.trip.config import RouteConfig
from app.domain.trip.types import Leg, Mode, Point


def haversine_km(a: Point, b: Point) -> float:
    r = 6371.0088
    p1, p2 = math.radians(a.lat), math.radians(b.lat)
    dphi = p2 - p1
    dlmb = math.radians(b.lon - a.lon)
    h = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


class RoadMetrics(Protocol):
    """Road distance (km) and driving / walking minutes between two points."""

    def prefetch(self, points: list[Point]) -> None: ...
    def road_km(self, a: Point, b: Point) -> float: ...
    def drive_min(self, a: Point, b: Point) -> float | None: ...
    def walk_min(self, a: Point, b: Point) -> float | None: ...


class StraightLine:
    """Default metrics: no data beyond coordinates."""

    def __init__(self, detour_factor: float) -> None:
        self.detour = detour_factor

    def prefetch(self, points: list[Point]) -> None:
        return None

    def road_km(self, a: Point, b: Point) -> float:
        return haversine_km(a, b) * self.detour

    def drive_min(self, a: Point, b: Point) -> float | None:
        return None

    def walk_min(self, a: Point, b: Point) -> float | None:
        return None


class Travel:
    def __init__(
        self, cfg: RouteConfig, segment: str, transport: str, metrics: RoadMetrics | None = None
    ) -> None:
        self.cfg = cfg
        self.segment = segment
        self.transport = transport
        self.metrics = metrics or StraightLine(cfg.travel.detour_factor)

    # -- mode ------------------------------------------------------------------------------------

    def default_mode(self, km: float) -> Mode:
        """SSOT §4/§7: the default mode follows the budget segment; own car / taxi override it."""
        if self.transport == "own_car":
            return Mode.car
        if self.transport == "taxi":
            return Mode.walk if km <= 0.5 else Mode.taxi
        rule = self.cfg.travel.mode_rules[self.segment]
        if km <= rule.walk_max_km:
            return Mode.walk
        if rule.then == "transit" or (rule.transit_max_km and km <= rule.transit_max_km):
            return Mode.transit
        return Mode.taxi

    # -- one leg ---------------------------------------------------------------------------------

    def minutes(self, mode: Mode, a: Point, b: Point) -> int:
        t = self.cfg.travel
        km = self.metrics.road_km(a, b)
        if mode is Mode.walk:
            real = self.metrics.walk_min(a, b)
            base = real if real is not None else km / t.speeds_kmh["walk"] * 60
        elif mode in (Mode.car, Mode.taxi, Mode.transfer):
            real = self.metrics.drive_min(a, b)
            if real is not None and mode is not Mode.transfer:
                base = real
            else:
                base = km / t.speeds_kmh[mode.value] * 60
        else:
            base = km / t.speeds_kmh["transit"] * 60
        return max(1, round(base + t.overhead_min[mode.value])) if km > 0.01 else 0

    def cost(self, mode: Mode, km: float) -> int:
        c = self.cfg.travel.costs
        if mode is Mode.walk:
            return 0
        if mode is Mode.transit:
            return c.transit_fare_kzt
        if mode is Mode.taxi:
            return round(c.taxi_base_kzt + c.taxi_per_km_kzt * km, -1)
        if mode is Mode.car:
            return round(c.car_per_km_kzt * km, -1)
        return 0  # transfer: priced per excursion day, see planner

    def leg(
        self, a: Point, b: Point, *, excursion_day: bool = False, mode: Mode | None = None
    ) -> Leg:
        """One leg. On an excursion day a long leg is a tour/transfer (own car: a drive).
        `mode` is the tourist's own choice for this leg and beats the default rules."""
        km = self.metrics.road_km(a, b)
        if mode is None:
            if excursion_day and km > self.cfg.travel.transfer_min_km:
                mode = Mode.car if self.transport == "own_car" else Mode.transfer
            else:
                mode = self.default_mode(km)
        return Leg(
            mode=mode,
            minutes=self.minutes(mode, a, b),
            distance_m=round(km * 1000),
            cost_kzt=self.cost(mode, km),
        )

    def minutes_between(
        self, a: Point, b: Point, *, excursion_day: bool = False, mode: Mode | None = None
    ) -> int:
        """Travel time used by the day solver (same mode rule as the final legs)."""
        return self.leg(a, b, excursion_day=excursion_day, mode=mode).minutes
