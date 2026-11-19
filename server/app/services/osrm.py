"""Road distances and times from OSRM's Table API (SSOT §7). Optional: without OSRM_URL the
planner uses straight-line distance x detour factor.

`prefetch(points)` asks for one distance/duration matrix per profile (car, foot) for all points of
a day, so a day costs two HTTP calls instead of one per pair. Pairs that were not prefetched, or a
failed request, fall back to the straight-line estimate."""

import logging

import httpx

from app.domain.trip.travel import StraightLine
from app.domain.trip.types import Point

log = logging.getLogger("jol.osrm")


class OsrmMetrics:
    def __init__(self, base_url: str, detour_factor: float, timeout_s: float = 5.0,
                 client: httpx.Client | None = None, foot_url: str | None = None) -> None:
        self.base = base_url.rstrip("/")
        # osrm-routed serves one profile per instance, so walking needs its own address; without
        # one, walking times are estimated rather than taken from car data
        self.foot_base = foot_url.rstrip("/") if foot_url else None
        self.client = client or httpx.Client(timeout=timeout_s)
        self.fallback = StraightLine(detour_factor)
        self._car: dict[tuple[Point, Point], tuple[float, float]] = {}  # (km, minutes)
        self._foot: dict[tuple[Point, Point], tuple[float, float]] = {}
        self._failed = False

    def prefetch(self, points: list[Point]) -> None:
        unique = list(dict.fromkeys(points))
        if len(unique) < 2 or self._failed:
            return
        targets = [("car", self.base, self._car)]
        if self.foot_base:
            targets.append(("foot", self.foot_base, self._foot))
        for profile, base, cache in targets:
            if all((a, b) in cache for a in unique for b in unique if a != b):
                continue
            try:
                self._table(base, profile, unique, cache)
            except (httpx.HTTPError, ValueError, KeyError) as exc:
                log.warning("OSRM unavailable, using straight-line estimates: %s", exc)
                self._failed = True
                return

    def _table(self, base: str, profile: str, points: list[Point], cache: dict) -> None:
        coords = ";".join(f"{p.lon:.6f},{p.lat:.6f}" for p in points)
        resp = self.client.get(
            f"{base}/table/v1/{profile}/{coords}",
            params={"annotations": "duration,distance"},
        )
        resp.raise_for_status()
        data = resp.json()
        if data.get("code") != "Ok":
            raise ValueError(f"OSRM answered {data.get('code')}")
        for i, a in enumerate(points):
            for j, b in enumerate(points):
                d, m = data["distances"][i][j], data["durations"][i][j]
                if i != j and d is not None and m is not None:
                    cache[a, b] = (d / 1000, m / 60)

    def road_km(self, a: Point, b: Point) -> float:
        hit = self._car.get((a, b)) or self._foot.get((a, b))
        return hit[0] if hit else self.fallback.road_km(a, b)

    def drive_min(self, a: Point, b: Point) -> float | None:
        hit = self._car.get((a, b))
        return hit[1] if hit else None

    def walk_min(self, a: Point, b: Point) -> float | None:
        hit = self._foot.get((a, b))
        return hit[1] if hit else None
