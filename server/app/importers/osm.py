"""Import places from OpenStreetMap through the Overpass API (phase 1).

Two modes, both safe to re-run:

* `seed` — resolves the curated list in `data/places_seed.yaml` (the core of the ~150 points)
  to OSM objects by name near a hint location, or by an explicit `osm: way/123`.
* `discover` — pulls candidate tourist POIs in Almaty and the excursion areas as unpublished
  drafts, so editors choose the rest of the ~150 in the admin.

Existing places are matched by (osm_type, osm_id) or slug, and only empty fields are filled:
an import never overwrites an editor's work. New places are created unpublished.
"""

import logging
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.hours import try_parse
from app.models import Dish, Place
from app.models.enums import CATEGORY_WEATHER, PlaceCategory, WeatherType

log = logging.getLogger("jol.import.osm")

DATA_DIR = Path(__file__).resolve().parents[2] / "data"

#: (south, west, north, east) areas for `discover`.
DISCOVER_AREAS: dict[str, tuple[float, float, float, float]] = {
    "almaty": (42.98, 76.70, 43.42, 77.20),
    "issyk": (43.20, 77.44, 43.29, 77.52),
    "kolsai_kaindy": (42.88, 78.25, 43.02, 78.50),
    "charyn": (43.30, 78.95, 43.42, 79.15),
}

# Order matters: first match wins.
_CATEGORY_RULES: list[tuple[str, set[str] | None, PlaceCategory]] = [
    ("aerialway", {"station", "cable_car", "gondola"}, PlaceCategory.cable_car),
    ("landuse", {"winter_sports"}, PlaceCategory.ski_resort),
    ("tourism", {"museum", "gallery"}, PlaceCategory.museum),
    ("tourism", {"viewpoint"}, PlaceCategory.viewpoint),
    ("tourism", {"theme_park", "zoo", "aquarium"}, PlaceCategory.activity),
    ("amenity", {"theatre", "concert_hall", "cinema", "arts_centre"}, PlaceCategory.theatre),
    ("amenity", {"marketplace"}, PlaceCategory.market),
    ("shop", {"mall", "department_store"}, PlaceCategory.mall),
    ("amenity", {"restaurant", "food_court"}, PlaceCategory.restaurant),
    ("amenity", {"cafe"}, PlaceCategory.cafe),
    ("amenity", {"bar", "pub", "nightclub"}, PlaceCategory.bar),
    ("amenity", {"place_of_worship"}, PlaceCategory.religious),
    ("leisure", {"ice_rink", "sports_centre", "water_park", "stadium"}, PlaceCategory.activity),
    ("leisure", {"park", "garden", "nature_reserve"}, PlaceCategory.park),
    ("boundary", {"national_park", "protected_area"}, PlaceCategory.nature),
    ("natural", None, PlaceCategory.nature),
    ("waterway", {"waterfall"}, PlaceCategory.nature),
    ("historic", {"monument", "memorial"}, PlaceCategory.monument),
    ("historic", None, PlaceCategory.attraction),
    ("tourism", {"attraction", "artwork"}, PlaceCategory.attraction),
]

# Objects that share a famous name but are never the place itself.
_NOISE_KEYS = {"highway", "public_transport", "railway", "office", "building:part", "route"}
_GOOD_KEYS = {"tourism", "leisure", "amenity", "historic", "natural", "aerialway", "shop",
              "landuse", "boundary", "waterway"}

_TRANSLIT = dict(zip(
    "абвгдеёжзийклмнопрстуфхцчшщъыьэюяәғқңөұүһі",
    ["a", "b", "v", "g", "d", "e", "e", "zh", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r",
     "s", "t", "u", "f", "kh", "ts", "ch", "sh", "shch", "", "y", "", "e", "yu", "ya", "a", "g",
     "q", "n", "o", "u", "u", "h", "i"],
    strict=True,
))


def slugify(text: str) -> str:
    out = "".join(_TRANSLIT.get(ch, ch) for ch in text.lower())
    out = re.sub(r"[^a-z0-9]+", "-", out).strip("-")
    return out[:110] or "place"


def category_from_tags(tags: dict[str, str]) -> PlaceCategory:
    for key, values, category in _CATEGORY_RULES:
        value = tags.get(key)
        if value is not None and (values is None or value in values):
            return category
    return PlaceCategory.other


def _coords(el: dict[str, Any]) -> tuple[float, float] | None:
    if "lat" in el and "lon" in el:
        return float(el["lat"]), float(el["lon"])
    center = el.get("center")
    if center:
        return float(center["lat"]), float(center["lon"])
    return None


def _int(value: str | None) -> int | None:
    if not value:
        return None
    m = re.match(r"^\s*(-?\d+)", value)
    return int(m.group(1)) if m else None


def element_fields(el: dict[str, Any]) -> dict[str, Any]:
    """OSM element -> Place columns (OSM-sourced ones only)."""
    tags = el.get("tags", {})
    coords = _coords(el)
    if coords is None:
        raise ValueError(f"{el.get('type')}/{el.get('id')} has no coordinates")
    hours = tags.get("opening_hours")
    street = " ".join(filter(None, [tags.get("addr:street"), tags.get("addr:housenumber")]))
    name_local = tags.get("name:ru") or tags.get("name") or ""
    return {
        "osm_type": el["type"],
        "osm_id": int(el["id"]),
        "name_ru": name_local,
        "name_en": tags.get("name:en") or tags.get("int_name") or name_local,
        "lat": coords[0],
        "lon": coords[1],
        "altitude_m": _int(tags.get("ele")),
        # Keep only hours we can evaluate; editors fix the rest by hand.
        "opening_hours": hours if hours and try_parse(hours) is not None else None,
        "website": tags.get("website") or tags.get("contact:website"),
        "phone": tags.get("phone") or tags.get("contact:phone"),
        "address": street or None,
        "category": category_from_tags(tags),
    }


def _score(el: dict[str, Any], hint: tuple[float, float], allow: set[str] = frozenset()) -> float:
    tags = el.get("tags", {})
    score = 0.0
    if (_GOOD_KEYS | allow) & tags.keys():
        score += 10
    if (_NOISE_KEYS - allow) & tags.keys():
        score -= 20
    if el["type"] in ("way", "relation"):
        score += 2  # areas are usually the place itself, nodes are often entrances
    coords = _coords(el)
    if coords:
        dlat, dlon = coords[0] - hint[0], (coords[1] - hint[1]) * 0.73  # cos(43°)
        score -= ((dlat**2 + dlon**2) ** 0.5) * 111  # −1 per km
    return score


def match_keys(match: str | None) -> set[str]:
    """Tag keys the seed filter asks for explicitly, e.g. highway for a pedestrian street."""
    keys = set(re.findall(r'\["([^"~=!]+)"', match or ""))
    return {k for k in keys if not k.startswith("name")}


def pick_candidate(
    elements: list[dict[str, Any]], hint: tuple[float, float], allow: set[str] = frozenset()
) -> dict | None:
    usable = [e for e in elements if _coords(e) is not None]
    if not usable:
        return None
    best = max(usable, key=lambda e: _score(e, hint, allow))
    return best if _score(best, hint, allow) > -15 else None


class OverpassClient:
    def __init__(self, url: str, timeout: float = 180, pause: float = 1.0) -> None:
        self.url = url
        self.pause = pause
        self.http = httpx.Client(timeout=timeout, headers={"User-Agent": "JoL-importer/0.1"})

    def query(self, ql: str) -> list[dict[str, Any]]:
        for attempt in range(3):
            r = self.http.post(self.url, data={"data": ql})
            if r.status_code in (429, 504):
                time.sleep(10 * (attempt + 1))
                continue
            r.raise_for_status()
            time.sleep(self.pause)  # be polite to the public Overpass instance
            return r.json().get("elements", [])
        r.raise_for_status()
        return []


def seed_query(entry: dict[str, Any]) -> str:
    if osm := entry.get("osm"):
        kind, osm_id = osm.split("/")
        return f"[out:json][timeout:60];{kind}({int(osm_id)});out center tags;"
    lat, lon = entry["near"]
    radius = int(entry.get("radius_m", 3000))
    return (
        f"[out:json][timeout:60];"
        f"nwr{entry['match']}(around:{radius},{lat},{lon});out center tags;"
    )


def discover_query(bbox: tuple[float, float, float, float]) -> str:
    b = ",".join(str(v) for v in bbox)
    parts = [
        '["tourism"~"^(museum|gallery|attraction|viewpoint|theme_park|zoo)$"]',
        '["historic"~"^(monument|memorial|castle|archaeological_site)$"]',
        '["amenity"~"^(theatre|marketplace|place_of_worship)$"]',
        '["leisure"~"^(park|ice_rink|water_park)$"]',
        '["shop"="mall"]',
        '["natural"~"^(peak|waterfall|gorge|water)$"]',
        '["aerialway"="station"]',
        '["amenity"~"^(restaurant|cafe)$"]["cuisine"~"kazakh|uzbek|uyghur|regional",i]',
    ]
    body = "".join(f'nwr{p}["name"]({b});' for p in parts)
    return f"[out:json][timeout:180];({body});out center tags;"


@dataclass
class ImportReport:
    created: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    unchanged: int = 0
    unresolved: list[str] = field(default_factory=list)

    def summary(self) -> str:
        lines = [
            f"created: {len(self.created)}, filled empty fields: {len(self.updated)}, "
            f"unchanged: {self.unchanged}, unresolved: {len(self.unresolved)}"
        ]
        lines += [f"  unresolved: {s}" for s in self.unresolved]
        return "\n".join(lines)


def _unique_slug(session: Session, base: str) -> str:
    slug, n = base, 2
    while session.scalar(select(Place.id).where(Place.slug == slug)) is not None:
        slug, n = f"{base}-{n}", n + 1
    return slug


def upsert_place(
    session: Session,
    osm: dict[str, Any],
    editorial: dict[str, Any] | None = None,
    slug: str | None = None,
) -> tuple[Place, str]:
    """Returns (place, "created" | "updated" | "unchanged")."""
    editorial = editorial or {}
    place = session.scalar(
        select(Place).where(Place.osm_type == osm["osm_type"], Place.osm_id == osm["osm_id"])
    )
    if place is None and slug:
        place = session.scalar(select(Place).where(Place.slug == slug))

    if place is None:
        values = {**osm, **{k: v for k, v in editorial.items() if v is not None}}
        category = PlaceCategory(values["category"])
        values.setdefault("weather_type", CATEGORY_WEATHER[category])
        values["weather_type"] = WeatherType(values["weather_type"])
        values["category"] = category
        base_slug = slug or slugify(values["name_en"] or values["name_ru"])
        values["slug"] = _unique_slug(session, base_slug)
        place = Place(**values, is_published=False)
        session.add(place)
        session.flush()
        return place, "created"

    changed = False
    for key, value in {**osm, **editorial}.items():
        if value in (None, "", []) or key in ("category", "weather_type"):
            continue
        if getattr(place, key) in (None, "", []):
            setattr(place, key, value)
            changed = True
    return place, "updated" if changed else "unchanged"


def import_seed(session: Session, client: OverpassClient, path: Path | None = None) -> ImportReport:
    path = path or DATA_DIR / "places_seed.yaml"
    entries = yaml.safe_load(path.read_text())["places"]
    report = ImportReport()
    for entry in entries:
        slug = entry["slug"]
        try:
            elements = client.query(seed_query(entry))
        except httpx.HTTPError as e:
            report.unresolved.append(f"{slug} (Overpass error: {e})")
            continue
        hint = tuple(entry.get("near") or (_coords(elements[0]) if elements else (0, 0)))
        el = pick_candidate(elements, hint, match_keys(entry.get("match")))  # type: ignore[arg-type]
        if el is None:
            report.unresolved.append(f"{slug} ({entry.get('match') or entry.get('osm')})")
            continue
        editorial = {
            "name_en": entry.get("name_en"),
            "name_ru": entry.get("name_ru"),
            "category": entry.get("category"),
            "weather_type": entry.get("weather_type"),
            "is_day_trip": entry.get("is_day_trip"),
            "tags": entry.get("tags"),
            "remoteness": entry.get("remoteness"),
        }
        place, status = upsert_place(session, element_fields(el), editorial, slug=slug)
        if dishes := entry.get("dishes"):
            _link_dishes(session, place, dishes)
        _record(report, status, slug)
        log.info("%s %s -> %s/%s", status, slug, el["type"], el["id"])
    session.commit()
    return report


def discover(
    session: Session, client: OverpassClient, areas: list[str] | None = None
) -> ImportReport:
    report = ImportReport()
    for area in areas or list(DISCOVER_AREAS):
        elements = client.query(discover_query(DISCOVER_AREAS[area]))
        log.info("%s: %d candidates", area, len(elements))
        for el in elements:
            try:
                fields = element_fields(el)
            except ValueError:
                continue
            if not fields["name_ru"]:
                continue
            _place, status = upsert_place(session, fields)
            _record(report, status, f"{el['type']}/{el['id']} {fields['name_ru']}")
        session.commit()
    return report


def _record(report: ImportReport, status: str, label: str) -> None:
    if status == "created":
        report.created.append(label)
    elif status == "updated":
        report.updated.append(label)
    else:
        report.unchanged += 1


def _link_dishes(session: Session, place: Place, slugs: list[str]) -> None:
    for slug in slugs:
        dish = session.scalar(select(Dish).where(Dish.slug == slug))
        if dish is not None and dish not in place.dishes:
            place.dishes.append(dish)


def seed_dishes(session: Session, path: Path | None = None) -> int:
    """Upsert dishes from data/dishes.yaml by slug; editor changes to texts are kept."""
    path = path or DATA_DIR / "dishes.yaml"
    count = 0
    for item in yaml.safe_load(path.read_text())["dishes"]:
        dish = session.scalar(select(Dish).where(Dish.slug == item["slug"]))
        if dish is None:
            session.add(Dish(**item))
            count += 1
            continue
        for key, value in item.items():
            if getattr(dish, key) in (None, ""):
                setattr(dish, key, value)
    session.commit()
    return count
