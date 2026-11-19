"""Address -> coordinates for "Уже забронировал" (Nominatim, OSM). Used only when the app sends
an address without coordinates; results are not stored beyond the stay itself."""

import logging
from typing import Protocol

import httpx

from app.core.config import Settings
from app.domain.trip.types import Point

log = logging.getLogger("jol.geocode")


class Geocoder(Protocol):
    def locate(self, address: str) -> Point | None: ...


class Nominatim:
    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        self.s = settings
        self.client = client

    def locate(self, address: str) -> Point | None:
        params = {"q": address, "format": "jsonv2", "limit": 1, "countrycodes": "kz"}
        headers = {"User-Agent": f"JoL/0.1 ({self.s.nominatim_contact})"}
        try:
            client = self.client or httpx.Client(timeout=5)
            resp = client.get(f"{self.s.nominatim_url.rstrip('/')}/search", params=params,
                              headers=headers)
            resp.raise_for_status()
            rows = resp.json()
            if not rows:
                return None
            return Point(float(rows[0]["lat"]), float(rows[0]["lon"]))
        except (httpx.HTTPError, ValueError, KeyError, IndexError) as exc:
            log.warning("Geocoding failed for %r: %s", address, exc)
            return None
