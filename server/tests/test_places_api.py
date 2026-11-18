"""API tests against PostGIS (run in CI; skipped without DATABASE_URL)."""

import pytest
from fastapi.testclient import TestClient

from app.core.db import get_session
from app.main import app
from app.models import Dish, Place
from app.models.enums import BudgetSegment, PlaceCategory, WeatherType

pytestmark = pytest.mark.db


@pytest.fixture
def api(db):
    app.dependency_overrides[get_session] = lambda: db
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def places(db):
    plov = Dish(slug="plov-t", name_en="Plov", name_ru="Плов")
    medeu = Place(
        slug="medeu-t", name_en="Medeu", name_ru="Медеу", lat=43.1575, lon=77.0587,
        category=PlaceCategory.activity, weather_type=WeatherType.outdoor,
        segment=BudgetSegment.mid, opening_hours="24/7", tags=["mountains", "sport"],
        rating=4.8, is_published=True,
    )
    museum = Place(
        slug="museum-t", name_en="Central Museum", name_ru="Центральный музей",
        lat=43.2350, lon=76.9500, category=PlaceCategory.museum,
        weather_type=WeatherType.indoor, segment=BudgetSegment.economy,
        opening_hours="Mo off; Tu-Su 10:00-18:00", photo_urls=["places/museum.jpg"],
        is_published=True,
    )
    cafe = Place(
        slug="cafe-t", name_en="Navat", name_ru="Нават", lat=43.236, lon=76.951,
        category=PlaceCategory.cafe, weather_type=WeatherType.indoor, is_published=True,
        dishes=[plov],
    )
    draft = Place(
        slug="draft-t", name_en="Draft", name_ru="Черновик", lat=43.2, lon=76.9,
        category=PlaceCategory.other, weather_type=WeatherType.mixed, is_published=False,
    )
    db.add_all([medeu, museum, cafe, draft])
    db.flush()
    return {"medeu": medeu, "museum": museum, "cafe": cafe, "draft": draft, "plov": plov}


def test_list_hides_drafts_and_localizes(api, places):
    r = api.get("/v1/places", params={"lang": "ru"})
    assert r.status_code == 200
    body = r.json()
    slugs = {p["slug"] for p in body["items"]}
    assert {"medeu-t", "museum-t", "cafe-t"} <= slugs and "draft-t" not in slugs
    medeu = next(p for p in body["items"] if p["slug"] == "medeu-t")
    assert medeu["name"] == "Медеу" and medeu["is_open_now"] is True


def test_filters(api, places):
    def slugs(**params):
        return {p["slug"] for p in api.get("/v1/places", params=params).json()["items"]}

    assert "museum-t" in slugs(weather_type="indoor")
    assert "medeu-t" not in slugs(weather_type="indoor")
    assert slugs(segment="mid") >= {"medeu-t"} and "museum-t" not in slugs(segment="mid")
    assert "medeu-t" in slugs(q="мед") and "medeu-t" in slugs(q="sport")
    assert "medeu-t" in slugs(open_now="true")  # 24/7
    assert "cafe-t" not in slugs(open_now="true")  # unknown hours are not "open"


def test_nearby_orders_by_distance(api, places):
    r = api.get("/v1/places/nearby", params={"lat": 43.236, "lon": 76.951, "radius_m": 2000})
    items = r.json()["items"]
    assert [p["slug"] for p in items][:2] == ["cafe-t", "museum-t"]
    assert items[0]["distance_m"] < items[1]["distance_m"]
    assert all(p["slug"] != "medeu-t" for p in items)  # ~9 km away


def test_place_detail(api, places):
    museum = places["museum"]
    r = api.get(f"/v1/places/{museum.id}", params={"lang": "en"})
    assert r.status_code == 200
    d = r.json()
    assert d["weekly_hours"][0] == {"weekday": 1, "intervals": []}
    assert d["weekly_hours"][1]["intervals"] == [{"opens": "10:00", "closes": "18:00"}]
    assert d["photo_urls"][0].endswith("/jol/places/museum.jpg")
    assert d["open_status_until"] is not None

    cafe = api.get(f"/v1/places/{places['cafe'].id}").json()
    assert [x["name"] for x in cafe["dishes"]] == ["Plov"]


def test_place_not_found_and_drafts_hidden(api, places):
    assert api.get("/v1/places/999999999").status_code == 404
    assert api.get(f"/v1/places/{places['draft'].id}").status_code == 404


def test_dish_with_places(api, places):
    r = api.get(f"/v1/dishes/{places['plov'].id}", params={"lang": "ru"})
    assert r.status_code == 200
    assert r.json()["name"] == "Плов"
    assert [p["slug"] for p in r.json()["places"]] == ["cafe-t"]


def test_config_and_style(client):
    cfg = client.get("/v1/config").json()
    assert cfg["style_url"].endswith("/v1/map/style.json")
    assert {r["id"] for r in cfg["offline_regions"]} == {"almaty", "excursions"}
    style = client.get("/v1/map/style.json", params={"lang": "ru"}).json()
    assert style["version"] == 8
    assert style["sources"]["protomaps"]["tiles"][0].endswith("/{z}/{x}/{y}.mvt")
