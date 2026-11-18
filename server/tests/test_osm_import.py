from pathlib import Path

import yaml

from app.importers.osm import (
    DATA_DIR,
    category_from_tags,
    discover_query,
    element_fields,
    match_keys,
    pick_candidate,
    seed_query,
    slugify,
)
from app.models.enums import PlaceCategory

MEDEU_HINT = (43.1575, 77.0587)


def test_slugify_transliterates_russian_and_kazakh():
    assert slugify("Каток Медеу") == "katok-medeu"
    assert slugify("Көлсай көлдері") == "kolsay-kolderi"
    assert slugify("  ---  ") == "place"


def test_category_rules():
    assert category_from_tags({"tourism": "museum"}) == PlaceCategory.museum
    assert category_from_tags({"leisure": "ice_rink"}) == PlaceCategory.activity
    assert category_from_tags({"aerialway": "station"}) == PlaceCategory.cable_car
    assert category_from_tags({"natural": "peak"}) == PlaceCategory.nature
    assert category_from_tags({"amenity": "cafe", "cuisine": "kazakh"}) == PlaceCategory.cafe
    assert category_from_tags({"foo": "bar"}) == PlaceCategory.other


def test_element_fields_way_with_center_and_bad_hours():
    el = {
        "type": "way", "id": 123, "center": {"lat": 43.1, "lon": 77.0},
        "tags": {"name": "Медеу", "name:en": "Medeu", "leisure": "ice_rink", "ele": "1691 m",
                 "opening_hours": "May-Sep 10:00-18:00", "addr:street": "Горная",
                 "addr:housenumber": "548"},
    }
    f = element_fields(el)
    assert (f["osm_type"], f["osm_id"]) == ("way", 123)
    assert (f["lat"], f["lon"]) == (43.1, 77.0)
    assert f["name_ru"] == "Медеу" and f["name_en"] == "Medeu"
    assert f["altitude_m"] == 1691
    assert f["opening_hours"] is None  # unparseable hours are left for editors
    assert f["address"] == "Горная 548"
    assert f["category"] == PlaceCategory.activity


def test_pick_candidate_prefers_the_place_over_a_bus_stop():
    stop = {"type": "node", "id": 1, "lat": 43.1576, "lon": 77.0588,
            "tags": {"name": "Медеу", "highway": "bus_stop"}}
    rink = {"type": "way", "id": 2, "center": {"lat": 43.157, "lon": 77.059},
            "tags": {"name": "Медеу", "leisure": "ice_rink"}}
    assert pick_candidate([stop, rink], MEDEU_HINT)["id"] == 2
    assert pick_candidate([stop], MEDEU_HINT) is None


def test_explicit_match_key_is_not_penalised():
    street = {"type": "way", "id": 3, "center": {"lat": 43.261, "lon": 76.944},
              "tags": {"name": "Жибек Жолы", "highway": "pedestrian"}}
    allow = match_keys('["highway"="pedestrian"]["name"~"Жибек",i]')
    assert allow == {"highway"}
    assert pick_candidate([street], (43.261, 76.944), allow)["id"] == 3


def test_queries():
    assert seed_query({"osm": "way/42"}) == "[out:json][timeout:60];way(42);out center tags;"
    q = seed_query({"match": '["tourism"="zoo"]', "near": [43.25, 76.96], "radius_m": 2500})
    assert 'nwr["tourism"="zoo"](around:2500,43.25,76.96)' in q
    assert "(42.98,76.7,43.42,77.2)" in discover_query((42.98, 76.70, 43.42, 77.20))


def test_seed_files_are_valid():
    places = yaml.safe_load(Path(DATA_DIR / "places_seed.yaml").read_text())["places"]
    slugs = [p["slug"] for p in places]
    assert len(slugs) == len(set(slugs))
    for p in places:
        assert p.get("osm") or (p.get("match") and p.get("near")), p["slug"]
        PlaceCategory(p["category"])
    dishes = yaml.safe_load(Path(DATA_DIR / "dishes.yaml").read_text())["dishes"]
    assert {"beshbarmak", "lagman", "plov", "baursak", "kumys", "shubat", "samsa"} <= {
        d["slug"] for d in dishes
    }
