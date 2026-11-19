"""HTTP clients for the routing engines (SSOT §7): OSRM for walking and driving, Valhalla for
public transport. Both implement the small protocols of `app/domain/directions.py`; any failure
returns None so the caller falls back to an estimate instead of an error page."""

import logging
from datetime import datetime

import httpx

from app.core.config import Settings
from app.domain.directions import RoadRoute, TransitRoute, parse_valhalla
from app.domain.trip.config import RouteConfig
from app.domain.trip.types import Point

log = logging.getLogger("jol.routing")


class OsrmRouter:
    """Route API of OSRM. One instance serves one profile (see Settings.osrm_foot_url)."""

    def __init__(self, car_url: str, foot_url: str, timeout_s: float = 5.0,
                 client: httpx.Client | None = None) -> None:
        self.base = {"car": car_url.rstrip("/"), "foot": foot_url.rstrip("/")}
        self.client = client or httpx.Client(timeout=timeout_s)

    def route(self, profile: str, a: Point, b: Point) -> RoadRoute | None:
        base = self.base.get(profile)
        if not base:
            return None
        coords = f"{a.lon:.6f},{a.lat:.6f};{b.lon:.6f},{b.lat:.6f}"
        try:
            resp = self.client.get(
                f"{base}/route/v1/{profile}/{coords}",
                params={"overview": "simplified", "geometries": "geojson", "steps": "false"},
            )
            resp.raise_for_status()
            data = resp.json()
            if data.get("code") != "Ok":
                return None
            route = data["routes"][0]
            path = [Point(lat, lon) for lon, lat in route["geometry"]["coordinates"]]
            return RoadRoute(route["duration"] / 60, route["distance"], path)
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
            log.warning("OSRM route failed: %s", exc)
            return None


class ValhallaRouter:
    """Multimodal route of Valhalla. Public transport appears once transit tiles built from GTFS
    are loaded; until then Valhalla only walks and `parse_valhalla` reports "no transit"."""

    def __init__(self, base_url: str, cfg: RouteConfig, timeout_s: float = 8.0,
                 client: httpx.Client | None = None) -> None:
        self.base = base_url.rstrip("/")
        self.cfg = cfg
        self.client = client or httpx.Client(timeout=timeout_s)

    def route(self, a: Point, b: Point, depart: datetime | None) -> TransitRoute | None:
        body: dict = {
            "locations": [
                {"lat": a.lat, "lon": a.lon, "type": "break"},
                {"lat": b.lat, "lon": b.lon, "type": "break"},
            ],
            "costing": "multimodal",
            "costing_options": {"transit": {"use_bus": 1.0, "use_rail": 0.5}},
            "directions_options": {"units": "kilometers", "language": "en-US"},
        }
        if depart is not None:
            body["date_time"] = {"type": 1, "value": depart.strftime("%Y-%m-%dT%H:%M")}
        try:
            resp = self.client.post(f"{self.base}/route", json=body)
            resp.raise_for_status()
            return parse_valhalla(resp.json(), self.cfg)
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("Valhalla route failed: %s", exc)
            return None


def build_routers(settings: Settings, cfg: RouteConfig
                  ) -> tuple[OsrmRouter | None, ValhallaRouter | None]:
    road = (
        OsrmRouter(settings.osrm_url, settings.osrm_foot_url, settings.osrm_timeout_s)
        if settings.osrm_url else None
    )
    transit = (
        ValhallaRouter(settings.valhalla_url, cfg, settings.valhalla_timeout_s)
        if settings.valhalla_url else None
    )
    return road, transit
