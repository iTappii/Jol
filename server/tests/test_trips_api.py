"""Trip endpoints against PostGIS: generate, read, claim, list, delete."""

import uuid
from datetime import date, timedelta

import pytest
from fakes import FakeGeocoder, FakeWeather
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.api.trips import get_geocoder, get_weather
from app.core.config import Settings, get_settings
from app.core.db import get_session
from app.core.tokens import create_access_token
from app.domain.trip.types import Condition, DayWeather, Point
from app.main import app
from app.models import DayPlan, Dish, Place, PlanItem, Trip, TripWish, User
from app.models.enums import BudgetSegment, PlaceCategory, WeatherType

pytestmark = pytest.mark.db


def place(slug, lat, lon, category, weather, segment="mid", tags=(), hours="09:00-20:00",
          rating=4.0, entry=0, check=None, visit=60, day_trip=False, dishes=(), published=True):
    return Place(
        slug=slug, name_en=slug.title(), name_ru=f"{slug} (ru)", lat=lat, lon=lon,
        category=PlaceCategory(category), weather_type=WeatherType(weather),
        segment=BudgetSegment(segment), tags=list(tags), opening_hours=hours, rating=rating,
        entry_price_kzt=entry, avg_check_kzt=check, visit_duration_min=visit,
        is_day_trip=day_trip, dishes=list(dishes), is_published=published,
    )


@pytest.fixture
def world(db):
    plov = Dish(slug="plov-t", name_en="Plov", name_ru="Плов")
    lagman = Dish(slug="lagman-t", name_en="Lagman", name_ru="Лагман")
    nobody = Dish(slug="nobody-t", name_en="Nobody serves", name_ru="Никто")
    p = {}
    rows = [
        ("medeu", 43.157, 77.058, "activity", "outdoor", "mid", ["mountains", "top"], "24/7",
         4.8, 3000, None, 120, False, []),
        ("kok-tobe", 43.233, 76.977, "viewpoint", "outdoor", "mid", ["views", "city"],
         "10:00-23:00", 4.5, 2500, None, 60, False, []),
        ("panfilov", 43.2588, 76.9528, "park", "outdoor", "economy", ["city", "history"], "24/7",
         4.4, 0, None, 60, False, []),
        ("museum", 43.2517, 76.9468, "museum", "indoor", "economy", ["culture", "history"],
         "10:00-18:00", 4.5, 1500, None, 90, False, []),
        ("opera", 43.2575, 76.9395, "theatre", "indoor", "mid", ["culture"], "10:00-21:00",
         4.7, 6000, None, 120, False, []),
        ("mega", 43.2030, 76.8930, "mall", "indoor", "mid", ["shopping"], "10:00-22:00", 4.2, 0,
         None, 60, False, []),
        ("ascension", 43.2587, 76.9538, "religious", "mixed", "economy", ["history"],
         "08:00-19:00", 4.6, 0, None, 45, False, []),
        ("charyn", 43.355, 79.080, "nature", "outdoor", "mid", ["nature"], "24/7", 4.8, 1500,
         None, 180, True, []),
        ("navat", 43.237, 76.951, "restaurant", "indoor", "mid", [], "10:00-23:00", 4.6, 0,
         7000, 60, False, [plov]),
        ("lagman-cafe", 43.250, 76.950, "cafe", "indoor", "economy", [], "09:00-21:00", 4.1, 0,
         2500, 60, False, [lagman]),
        ("coffee", 43.256, 76.950, "cafe", "indoor", "economy", [], "08:00-22:00", 4.2, 0, 1800,
         45, False, []),
        ("draft", 43.24, 76.95, "museum", "indoor", "mid", [], "10:00-18:00", 5.0, 0, None, 60,
         False, []),
    ]
    for (slug, lat, lon, cat, wt, seg, tags, hours, rating, entry, check, visit, trip_, dishes
         ) in rows:
        p[slug] = place(slug, lat, lon, cat, wt, seg, tags, hours, rating, entry, check, visit,
                        trip_, dishes, published=slug != "draft")
    db.add_all([plov, lagman, nobody, *p.values()])
    db.flush()
    p.update(plov=plov, lagman=lagman, nobody=nobody)
    return p


@pytest.fixture
def env(db, world):
    weather, geocoder = FakeWeather(), FakeGeocoder()
    app.dependency_overrides[get_session] = lambda: db
    app.dependency_overrides[get_weather] = lambda: weather
    app.dependency_overrides[get_geocoder] = lambda: geocoder
    yield type("Env", (), {"api": TestClient(app), "db": db, "w": world, "weather": weather,
                           "geo": geocoder})
    app.dependency_overrides.clear()


def user(db, email="t@example.com"):
    u = User(email=email)
    db.add(u)
    db.flush()
    return u


def auth(u):
    return {"Authorization": f"Bearer {create_access_token(u.id, get_settings())}"}


def trip_auth(token):
    return {"Authorization": f"Trip {token}"}


FUTURE = (date.today() + timedelta(days=3)).isoformat()


def request(**kw):
    body = {"days": 3, "start_date": FUTURE, "budget": {"amount": 300_000, "per": "trip"}}
    body.update(kw)
    return body


# --- generate ----------------------------------------------------------------------------------


def test_anonymous_generation_returns_a_full_plan_and_a_claim_token(env):
    r = env.api.post("/v1/trips/generate", json=request())
    assert r.status_code == 200, r.text
    t = r.json()
    assert t["saved"] is False and len(t["claim_token"]) >= 32
    assert t["days_count"] == 3 and len(t["days"]) == 3
    day = t["days"][0]
    assert day["date"] == FUTURE and day["weather"]["source"] == "climate"
    # the fixture has only 7 city sights for 3 days, so per-day pace limits can't be checked here
    sights = [i for d in t["days"] for i in d["items"] if i["kind"] == "sight"]
    assert 5 <= len(sights) <= 7 and all(d["items"] for d in t["days"])
    first = day["items"][0]
    assert first["place"]["name"] and first["reason"] and first["start_minute"] >= 570
    assert first["leg_to_next"]["mode"] in {"walk", "transit", "taxi", "car", "transfer"}
    assert t["budget"]["planned_total_kzt"] == sum(d["total_kzt"] for d in t["days"])
    assert "draft" not in {i["place"]["slug"] for d in t["days"] for i in d["items"]}


def test_generation_is_stored(env):
    t = env.api.post("/v1/trips/generate", json=request()).json()
    trip = env.db.get(Trip, uuid.UUID(t["id"]))
    assert trip.user_id is None and trip.claim_token_hash and trip.generation_ms is not None
    assert trip.claim_token_hash != t["claim_token"]  # only the hash is stored
    days = env.db.scalars(select(DayPlan).where(DayPlan.trip_id == trip.id)).all()
    assert len(days) == 3
    assert env.db.scalar(select(func.count()).select_from(PlanItem)) > 0


def test_signed_in_generation_belongs_to_the_user_immediately(env):
    u = user(env.db)
    t = env.api.post("/v1/trips/generate", json=request(), headers=auth(u)).json()
    assert t["saved"] is True and t["claim_token"] is None
    assert env.db.get(Trip, uuid.UUID(t["id"])).user_id == u.id


@pytest.mark.parametrize("body", [
    {"days": 0}, {"days": 31}, {"days": 3, "start_date": "02.06.2026"},
    {"days": 3, "start_date": "2020-01-01"}, {"days": 3, "styles": ["parties"]},
    {"days": 3, "currency": "GBP"},
])
def test_bad_requests_are_422(env, body):
    assert env.api.post("/v1/trips/generate", json=body).status_code == 422


def test_dates_unknown_is_allowed(env):
    t = env.api.post("/v1/trips/generate", json={"days": 2}).json()
    assert t["start_date"] is None and all(d["date"] is None for d in t["days"])


def test_wishes_are_planned_or_reported_with_a_reason(env):
    w = env.w
    t = env.api.post("/v1/trips/generate", json=request(
        days=4, place_ids=[w["medeu"].id, w["charyn"].id, w["opera"].id, 999_999],
        dish_ids=[w["plov"].id, w["lagman"].id, w["nobody"].id], language="ru")).json()
    wishes = {(x["kind"], (x["place"] or x["dish"])["id"]): x for x in t["wishes"]}
    assert len(t["wishes"]) == 6  # the unknown place id is dropped
    for key in (("place", w["medeu"].id), ("place", w["charyn"].id), ("place", w["opera"].id),
                ("dish", w["plov"].id), ("dish", w["lagman"].id)):
        assert wishes[key]["status"] == "planned", key
    nobody = wishes[("dish", w["nobody"].id)]
    assert nobody["status"] == "unplaced" and nobody["unplaced_reason"] == "no_place_for_dish"
    assert nobody["reason_text"].startswith("Пока нет места")
    planned = {i["place"]["id"] for d in t["days"] for i in d["items"]}
    assert {w["medeu"].id, w["charyn"].id, w["opera"].id, w["navat"].id} <= planned
    charyn_day = next(d for d in t["days"] if any(i["place"]["id"] == w["charyn"].id
                                                  for i in d["items"]))
    assert charyn_day["is_excursion"] and charyn_day["index"] in (1, 2)
    assert t["days"][0]["is_excursion"] is False and t["days"][-1]["is_excursion"] is False


def test_trip_too_short_for_an_excursion_is_reported(env):
    t = env.api.post("/v1/trips/generate", json=request(
        days=2, place_ids=[env.w["charyn"].id])).json()
    w = t["wishes"][0]
    assert w["status"] == "unplaced" and w["unplaced_reason"] == "trip_too_short"
    assert "3" in w["reason_text"]


def test_wishes_are_stored_on_the_trip(env):
    t = env.api.post("/v1/trips/generate", json=request(place_ids=[env.w["medeu"].id])).json()
    rows = env.db.scalars(select(TripWish).where(TripWish.trip_id == uuid.UUID(t["id"]))).all()
    assert [(r.kind.value, r.place_id) for r in rows] == [("place", env.w["medeu"].id)]


def test_top_route_ignores_everything_after_step_two(env):
    t = env.api.post("/v1/trips/generate", json=request(
        top_route=True, place_ids=[env.w["opera"].id], styles=["nightlife"], quiet=True,
        lodging_mode="booked", stays=[{"address": "x", "price_per_night": 10_000}])).json()
    assert t["is_top_route"] and t["wishes"] == [] and t["stays"] == [] and t["styles"] == []
    assert t["lodging_mode"] == "ignore" and t["quiet"] is False


def test_styles_and_quiet_chip(env):
    t = env.api.post("/v1/trips/generate", json=request(styles=["quiet", "history"])).json()
    assert t["quiet"] is True and set(t["styles"]) == {"quiet", "history"}


# --- weather ------------------------------------------------------------------------------------


def test_forecast_is_used_and_stored_per_day(env):
    start = date.fromisoformat(FUTURE)
    rain = DayWeather("forecast", Condition.rain, 14, 8, 85, 5, 61)
    clear = DayWeather("forecast", Condition.clear, 24, 12, 5, 2, 1)
    env.weather.data = {start: rain, start + timedelta(days=1): clear,
                        start + timedelta(days=2): clear}
    t = env.api.post("/v1/trips/generate", json=request(
        place_ids=[env.w["medeu"].id, env.w["museum"].id])).json()
    assert [d["weather"]["condition"] for d in t["days"]] == ["rain", "clear", "clear"]
    assert t["days"][0]["weather"]["source"] == "forecast"
    where = {i["place"]["slug"]: d["index"] for d in t["days"] for i in d["items"]}
    assert where["museum"] == 0 and where["medeu"] != 0  # indoor on the rainy day


def test_weather_failure_falls_back_to_climate_with_a_warning(env):
    env.weather.ok = False
    t = env.api.post("/v1/trips/generate", json=request(language="en")).json()
    assert {w["code"] for w in t["warnings"]} >= {"forecast_unavailable"}
    assert all(d["weather"]["source"] == "climate" for d in t["days"])


# --- budget and lodging -------------------------------------------------------------------------


def test_currency_is_converted_and_segment_derived(env):
    s = get_settings()
    t = env.api.post("/v1/trips/generate", json=request(
        currency="USD", budget={"amount": 100, "per": "trip", "includes_lodging": False})
    ).json()
    assert t["budget"]["budget_total_kzt"] == round(100 * s.kzt_per_usd)
    # 100 USD / 3 days ≈ 16 800 KZT a day: Economy
    assert t["budget"]["segment"] == "economy" and t["budget"]["currency"] == "USD"


def test_chosen_segment_wins_over_the_amount(env):
    t = env.api.post("/v1/trips/generate", json=request(
        budget={"segment": "premium"})).json()
    assert t["budget"]["segment"] == "premium" and t["budget"]["daily_budget_kzt"] is None
    assert not [w for w in t["warnings"] if "over_budget" in w["code"]]


def test_over_budget_warning_is_localized(env):
    t = env.api.post("/v1/trips/generate", json=request(
        budget={"amount": 15_000, "per": "trip"}, language="ru")).json()
    codes = {w["code"] for w in t["warnings"]}
    assert "trip_over_budget" in codes
    msg = next(w["message"] for w in t["warnings"] if w["code"] == "trip_over_budget")
    assert "₸" in msg and "бюджете" in msg
    assert t["budget"]["over_budget_pct"] and t["budget"]["over_budget_pct"] > 15


def test_booked_stay_is_geocoded_and_priced_per_night(env):
    env.geo.known = {"Abay 10, Almaty": Point(43.24, 76.93)}
    t = env.api.post("/v1/trips/generate", json=request(
        lodging_mode="booked", stays=[{"address": "Abay 10, Almaty", "price_per_night": 20_000}],
        budget={"amount": 300_000, "per": "trip", "includes_lodging": True})).json()
    stay = t["stays"][0]
    assert (stay["lat"], stay["lon"]) == (43.24, 76.93) and stay["price_per_night_kzt"] == 20_000
    assert [d["lodging_kzt"] for d in t["days"]] == [20_000, 20_000, 0]
    assert (t["days"][0]["base_lat"], t["days"][0]["base_lon"]) == (43.24, 76.93)
    assert t["budget"]["planned_lodging_kzt"] == 40_000
    assert t["budget"]["daily_budget_kzt"] == (300_000 - 40_000) // 3  # lodging comes off the top
    assert env.geo.asked == ["Abay 10, Almaty"]


def test_stay_with_coordinates_is_not_geocoded(env):
    t = env.api.post("/v1/trips/generate", json=request(
        lodging_mode="booked",
        stays=[{"lat": 43.21, "lon": 76.91, "price_per_night": 10_000}])).json()
    assert env.geo.asked == [] and t["stays"][0]["lat"] == 43.21


def test_unknown_address_falls_back_to_the_centre_with_a_warning(env):
    t = env.api.post("/v1/trips/generate", json=request(
        lodging_mode="booked", stays=[{"address": "nowhere", "price_per_night": 10_000}])).json()
    assert "stay_not_found" in {w["code"] for w in t["warnings"]}
    assert t["stays"][0]["lat"] is None
    assert t["days"][0]["base_lat"] == pytest.approx(43.2389)


def test_booking_link_is_not_geocoded(env):
    t = env.api.post("/v1/trips/generate", json=request(
        lodging_mode="booked",
        stays=[{"address": "https://booking.example/hotel/1", "price_per_night": 10_000}])).json()
    assert env.geo.asked == [] and "links_not_supported" in {w["code"] for w in t["warnings"]}


def test_two_stays_with_different_prices(env):
    t = env.api.post("/v1/trips/generate", json=request(
        days=4, lodging_mode="booked", stays=[
            {"lat": 43.24, "lon": 76.95, "price_per_night": 10_000, "first_night": 0,
             "last_night": 1},
            {"lat": 43.20, "lon": 76.90, "price_per_night": 30_000, "first_night": 2},
        ])).json()
    assert [d["lodging_kzt"] for d in t["days"]] == [10_000, 10_000, 30_000, 0]
    assert len(t["stays"]) == 2


def test_suggest_mode_uses_the_price_and_starts_from_the_centre(env):
    t = env.api.post("/v1/trips/generate", json=request(
        lodging_mode="suggest", stays=[{"price_per_night": 25_000}])).json()
    assert [d["lodging_kzt"] for d in t["days"]] == [25_000, 25_000, 0]
    assert t["days"][0]["base_lat"] == pytest.approx(43.2389)


# --- access, claim, list, delete ------------------------------------------------------------------


def test_reading_needs_the_token_or_the_owner(env):
    t = env.api.post("/v1/trips/generate", json=request()).json()
    url = f"/v1/trips/{t['id']}"
    assert env.api.get(url, headers=trip_auth(t["claim_token"])).status_code == 200
    assert env.api.get(url).status_code == 404
    assert env.api.get(url, headers=trip_auth("wrong")).status_code == 404
    stranger = user(env.db, "stranger@example.com")
    assert env.api.get(url, headers=auth(stranger)).status_code == 404
    assert env.api.get("/v1/trips/not-a-uuid").status_code == 404
    assert env.api.get(f"/v1/trips/{uuid.uuid4()}").status_code == 404


def test_the_token_is_not_returned_when_reading(env):
    t = env.api.post("/v1/trips/generate", json=request()).json()
    got = env.api.get(f"/v1/trips/{t['id']}", headers=trip_auth(t["claim_token"])).json()
    assert got["claim_token"] is None and got["days"] == t["days"]


def test_claim_attaches_the_trip_and_retires_the_token(env):
    t = env.api.post("/v1/trips/generate", json=request()).json()
    u = user(env.db)
    url = f"/v1/trips/{t['id']}"
    r = env.api.post(f"{url}/claim", json={"claim_token": t["claim_token"]}, headers=auth(u))
    assert r.status_code == 200 and r.json()["saved"] is True
    assert env.api.get(url, headers=trip_auth(t["claim_token"])).status_code == 404  # token dead
    assert env.api.get(url, headers=auth(u)).status_code == 200
    again = env.api.post(f"{url}/claim", json={"claim_token": "anything"}, headers=auth(u))
    assert again.status_code == 200  # idempotent for the owner
    other = user(env.db, "other@example.com")
    assert env.api.post(f"{url}/claim", json={"claim_token": t["claim_token"]},
                        headers=auth(other)).status_code == 404


def test_claim_needs_sign_in_and_the_right_token(env):
    t = env.api.post("/v1/trips/generate", json=request()).json()
    url = f"/v1/trips/{t['id']}/claim"
    assert env.api.post(url, json={"claim_token": t["claim_token"]}).status_code == 401
    u = user(env.db)
    assert env.api.post(url, json={"claim_token": "wrong"}, headers=auth(u)).status_code == 404
    assert env.db.get(Trip, uuid.UUID(t["id"])).user_id is None


def test_list_shows_only_my_trips_newest_first(env):
    a, b = user(env.db, "a@example.com"), user(env.db, "b@example.com")
    first = env.api.post("/v1/trips/generate", json=request(days=2), headers=auth(a)).json()
    second = env.api.post("/v1/trips/generate", json=request(days=4), headers=auth(a)).json()
    env.api.post("/v1/trips/generate", json=request(), headers=auth(b))
    # one transaction means one now(): space the creation times out explicitly
    env.db.get(Trip, uuid.UUID(first["id"])).created_at -= timedelta(hours=1)
    env.db.flush()
    env.api.post("/v1/trips/generate", json=request())  # anonymous: nobody's list
    r = env.api.get("/v1/trips", headers=auth(a)).json()["items"]
    assert [i["id"] for i in r] == [second["id"], first["id"]]
    assert r[0]["days_count"] == 4 and r[0]["items_count"] > 0
    assert env.api.get("/v1/trips").status_code == 401


def test_delete_by_owner_or_token_removes_everything(env):
    t = env.api.post("/v1/trips/generate", json=request(place_ids=[env.w["medeu"].id])).json()
    url = f"/v1/trips/{t['id']}"
    assert env.api.delete(url).status_code == 404
    assert env.api.delete(url, headers=trip_auth(t["claim_token"])).status_code == 204
    assert env.api.get(url, headers=trip_auth(t["claim_token"])).status_code == 404
    for model in (DayPlan, PlanItem, TripWish):
        assert env.db.scalar(select(func.count()).select_from(model)) == 0


def test_generation_is_rate_limited_per_ip(env):
    limit = get_settings().rate_limit_generate_per_minute
    codes = [env.api.post("/v1/trips/generate", json={"days": 1}).status_code
             for _ in range(limit + 2)]
    assert codes[:limit] == [200] * limit and codes[-1] == 429


def test_settings_default_limits_are_sane():
    s = Settings(environment="test")
    assert 1 <= s.rate_limit_generate_per_minute <= 60
