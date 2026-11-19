"""Phase 4 against PostGIS: forecasts by cell, the three triggers, proposals (list / accept /
decline), the evening push, "best time", the push token. The trigger tests drive the same functions
the scheduled jobs call, with a fake weather provider and a fixed clock."""

import uuid
from datetime import UTC, date, datetime, time, timedelta

import pytest
from fakes import FakeWeather
from test_trips_api import (  # noqa: F401  (fixtures)
    auth,
    env,
    request,
    trip_auth,
    user,
    world,
)
from test_trips_api import place as make_place

from app.domain.hours import ALMATY
from app.domain.trip.config import get_route_config
from app.domain.trip.types import Condition, DayWeather, HourWeather
from app.domain.trip.weather import (
    city_cell,
    day_weather_to_dict,
    place_cell,
    typical_day,
    typical_hour,
)
from app.models import DayPlan, Place, PlanItem, PlanProposal, Trip
from app.models.enums import ItemStatus, ProposalKind, ProposalStatus, SnapshotKind
from app.services import adapt
from app.services import weather_store as store
from app.services.plan_edit import EditDeps, load_places
from app.services.push import ConsolePush
from app.services.trips import almaty_today, load_trip, to_place_info

pytestmark = pytest.mark.db

CFG = get_route_config()
TODAY = almaty_today()


def deps(env):  # noqa: F811
    from app.core.config import get_settings

    return EditDeps(get_settings(), CFG, None)


def dates(n, start=1):
    return [TODAY + timedelta(days=start + i) for i in range(n)]


def forecast(*conditions, start=1):
    return {d: typical_day(Condition(c)) for d, c in zip(dates(len(conditions), start),
                                                         conditions, strict=True)}


def make_trip(env, conditions, *, start=1, user_=None, **kw):  # noqa: F811
    """A trip generated under the forecast `conditions` (one per day)."""
    env.weather.data = forecast(*conditions, start=start)
    body = request(days=len(conditions), start_date=(TODAY + timedelta(days=start)).isoformat(),
                   **kw)
    headers = auth(user_) if user_ else None
    r = env.api.post("/v1/trips/generate", json=body, headers=headers)
    assert r.status_code == 200, r.text
    t = r.json()
    return t, (headers or trip_auth(t["claim_token"]))


def new_forecast(env, *conditions, start=1, cells=None, now_at=None, current=None):  # noqa: F811
    """What the 21:00 job sees: daily forecast saved per cell, written into the trips."""
    provider = FakeWeather(forecast(*conditions, start=start), cells=cells, current=current)
    now = now_at or datetime.now(UTC)
    store.refresh(env.db, provider, CFG, SnapshotKind.daily, TODAY, now)
    adapt.apply_forecast(env.db, CFG, TODAY)
    return provider


def add_places(env, rows):  # noqa: F811
    """Places published *after* the trip was made: free for a rebuild or an indoor alternative
    (the small test world is otherwise used up by the plan)."""
    from sqlalchemy import select

    have = set(env.db.scalars(select(Place.slug)))
    env.db.add_all([make_place(*r) for r in rows if r[0] not in have])
    env.db.flush()


INDOOR = [
    ("extra-museum", 43.2600, 76.9500, "museum", "indoor", "economy", ["culture"], "09:00-20:00",
     4.4, 1000),
    ("extra-gallery", 43.2550, 76.9400, "museum", "indoor", "economy", ["culture"], "09:00-20:00",
     4.2, 800),
    ("extra-theatre", 43.2500, 76.9600, "theatre", "indoor", "mid", ["culture"], "09:00-20:00",
     4.6, 2000),
]
CITY_SIGHTS = [
    (f"extra-{n}", 43.24 + 0.004 * i, 76.94 + 0.004 * i, "monument" if i % 2 else "museum",
     "outdoor" if i % 2 else "indoor", "economy", ["city", "culture"], "09:00-20:00", 4.0, 500)
    for i, n in enumerate("abcdef")
]


def fresh(env, t):  # noqa: F811
    env.db.expire_all()
    return load_trip(env.db, uuid.UUID(t["id"]))


def day_places(env, trip, index):  # noqa: F811
    day = trip.day_plans[index]
    return [i.place.slug for i in day.items]


# --- generation by cell --------------------------------------------------------------------------


def test_generation_reads_the_weather_of_each_place_and_keeps_it_per_day(env):  # noqa: F811
    env.w["medeu"].altitude_m = 1700
    env.w["charyn"].altitude_m = 600
    env.db.flush()
    medeu_cell = place_cell(CFG, to_place_info(env.w["medeu"]))
    rain = {d: typical_day(Condition.rain) for d in dates(3)}
    env.weather.cells = {medeu_cell.key: rain}
    t, _ = make_trip(env, ["clear", "clear", "clear"])
    assert env.weather.cell_calls == 1  # one request for all the cells
    slugs = {i["place"]["slug"] for d in t["days"] for i in d["items"]}
    assert "medeu" not in slugs  # raining where it is, though the city is clear
    trip = fresh(env, t)
    for day in trip.day_plans:
        assert day.weather_score is not None and 0 <= day.weather_score <= 1
        assert medeu_cell.key in day.cell_weather
        assert day.cell_weather[medeu_cell.key]["condition"] == "rain"
        assert city_cell(CFG).key not in day.cell_weather  # the city has its own column


def test_a_failed_cell_forecast_is_a_warning_not_an_error(env):  # noqa: F811
    env.w["medeu"].altitude_m = 1700
    env.db.flush()
    env.weather.ok = False
    t, _ = make_trip(env, ["clear", "clear", "clear"])
    assert [w["code"] for w in t["warnings"]].count("forecast_unavailable") == 1


def test_trips_without_dates_do_not_ask_for_cell_weather(env):  # noqa: F811
    r = env.api.post("/v1/trips/generate", json=request(start_date=None))
    assert r.status_code == 200
    assert env.weather.cell_calls == 0


# --- trigger 1: tomorrow got worse ---------------------------------------------------------------


def swap_scenario(env, user_=None):  # noqa: F811
    """Planned for [clear, rain, clear, clear] (outdoor on clear days, indoor on the rainy one);
    the new forecast turns the first day to rain and the second to clear."""
    t, h = make_trip(env, ["clear", "rain", "clear", "clear"], user_=user_)
    new_forecast(env, "rain", "clear", "clear", "clear")
    return t, h


def test_tomorrow_turning_to_rain_proposes_a_swap_and_changes_nothing(env):  # noqa: F811
    t, h = swap_scenario(env)
    trip = fresh(env, t)
    before = [(d.version, day_places(env, trip, i)) for i, d in enumerate(trip.day_plans)]
    made = adapt.evaluate_trip(env.db, trip, deps(env), TODAY)
    assert [(p.kind, p.status) for p in made] == [(ProposalKind.swap_days, ProposalStatus.proposed)]
    p = made[0].payload
    assert {p["day_id"], p["other_id"]} == {t["days"][0]["id"], t["days"][1]["id"]}
    assert p["reason"] == "drop" and p["score_after"] > p["score_now"]
    trip = fresh(env, t)  # the plan is exactly as it was
    assert [(d.version, day_places(env, trip, i)) for i, d in enumerate(trip.day_plans)] == before
    assert trip.day_plans[0].weather["condition"] == "rain"  # ...but the forecast is updated
    assert trip.day_plans[0].weather["source"] == "forecast"


def test_the_proposal_is_listed_with_texts_in_the_trip_language(env):  # noqa: F811
    t, h = swap_scenario(env)
    adapt.evaluate_trip(env.db, fresh(env, t), deps(env), TODAY)
    r = env.api.get(f"/v1/trips/{t['id']}/proposals", headers=h)
    assert r.status_code == 200, r.text
    (p,) = r.json()["items"]
    assert p["kind"] == "swap_days" and p["status"] == "proposed"
    assert p["title"].lower().startswith("rain tomorrow") and "swap day 1 and day 2" in p["title"]
    assert p["day"]["index"] == 0 and p["other_day"]["index"] == 1
    assert p["day"]["condition"] == "rain" and p["other_day"]["condition"] == "clear"
    assert p["body"] and p["expires_at"]
    # the same call without the token is a 404, like the trip itself
    assert env.api.get(f"/v1/trips/{t['id']}/proposals").status_code == 404


def test_accepting_swaps_the_two_days_in_one_edit(env):  # noqa: F811
    t, h = swap_scenario(env)
    trip = fresh(env, t)
    first, second = day_places(env, trip, 0), day_places(env, trip, 1)
    versions = [d.version for d in trip.day_plans]
    adapt.evaluate_trip(env.db, trip, deps(env), TODAY)
    (pid,) = [p["id"] for p in env.api.get(f"/v1/trips/{t['id']}/proposals", headers=h
                                           ).json()["items"]]
    r = env.api.post(f"/v1/trips/{t['id']}/proposals/{pid}/accept", headers=h)
    assert r.status_code == 200, r.text
    days = r.json()["days"]
    assert sorted(i["place"]["slug"] for i in days[0]["items"]) == sorted(second)
    assert sorted(i["place"]["slug"] for i in days[1]["items"]) == sorted(first)
    assert [d["version"] for d in days][:2] == [versions[0] + 1, versions[1] + 1]
    assert days[0]["version"] != versions[0] and days[2]["version"] == versions[2]
    assert [d["date"] for d in days] == [d["date"] for d in t["days"]]  # dates stay
    trip = fresh(env, t)
    assert trip.day_plans[0].weather["condition"] == "rain"  # the day keeps its own weather
    # the weather reference moved with the plan: the next evening there is nothing to offer
    assert env.db.get(PlanProposal, uuid.UUID(pid)).status is ProposalStatus.accepted
    assert adapt.evaluate_trip(env.db, trip, deps(env), TODAY) == []
    assert env.api.get(f"/v1/trips/{t['id']}/proposals", headers=h).json()["items"] == []


def test_accepting_twice_is_harmless(env):  # noqa: F811
    t, h = swap_scenario(env)
    (p,) = adapt.evaluate_trip(env.db, fresh(env, t), deps(env), TODAY)
    url = f"/v1/trips/{t['id']}/proposals/{p.id}/accept"
    first = env.api.post(url, headers=h)
    again = env.api.post(url, headers=h)
    assert first.status_code == again.status_code == 200
    assert [d["version"] for d in first.json()["days"]] == [d["version"] for d in
                                                             again.json()["days"]]


def test_declining_keeps_the_plan_and_the_same_drop_is_not_offered_again(env):  # noqa: F811
    t, h = swap_scenario(env)
    trip = fresh(env, t)
    (p,) = adapt.evaluate_trip(env.db, trip, deps(env), TODAY)
    before = [day_places(env, trip, i) for i in range(4)]
    r = env.api.post(f"/v1/trips/{t['id']}/proposals/{p.id}/decline", headers=h)
    assert r.status_code == 204
    trip = fresh(env, t)
    assert [day_places(env, trip, i) for i in range(4)] == before
    assert env.db.get(PlanProposal, p.id).status is ProposalStatus.declined
    assert adapt.evaluate_trip(env.db, trip, deps(env), TODAY) == []
    assert env.api.post(f"/v1/trips/{t['id']}/proposals/{p.id}/accept", headers=h
                        ).status_code == 409  # answered: gone


def test_an_edit_after_the_proposal_makes_it_stale(env):  # noqa: F811
    t, h = swap_scenario(env)
    (p,) = adapt.evaluate_trip(env.db, fresh(env, t), deps(env), TODAY)
    day = t["days"][0]
    victim = next(i for i in day["items"] if i["kind"] == "sight")
    r = env.api.post(f"/v1/trips/{t['id']}/edits", headers=h, json={
        "client_id": uuid.uuid4().hex, "base_versions": [{"day_id": day["id"],
                                                          "version": day["version"]}],
        "ops": [{"op": "remove", "day_id": day["id"], "item_id": victim["id"]}]})
    assert r.status_code == 200, r.text
    r = env.api.post(f"/v1/trips/{t['id']}/proposals/{p.id}/accept", headers=h)
    assert r.status_code == 409 and r.json()["code"] == "proposal_stale"
    assert r.json()["detail"]
    assert env.db.get(PlanProposal, p.id).status is ProposalStatus.expired
    # the plan is as the tourist left it, not swapped
    assert victim["id"] not in {i.id for i in fresh(env, t).day_plans[0].items}


def test_a_listing_drops_proposals_the_plan_has_outgrown(env):  # noqa: F811
    t, h = swap_scenario(env)
    (p,) = adapt.evaluate_trip(env.db, fresh(env, t), deps(env), TODAY)
    day = fresh(env, t).day_plans[1]
    day.version += 1  # as if the tourist edited it on another device
    env.db.flush()
    assert env.api.get(f"/v1/trips/{t['id']}/proposals", headers=h).json()["items"] == []
    assert env.db.get(PlanProposal, p.id).status is ProposalStatus.expired
    r = env.api.post(f"/v1/trips/{t['id']}/proposals/{p.id}/accept", headers=h)
    assert r.status_code == 409 and r.json()["code"] == "proposal_gone"


def test_an_unanswered_proposal_expires(env):  # noqa: F811
    t, h = swap_scenario(env)
    (p,) = adapt.evaluate_trip(env.db, fresh(env, t), deps(env), TODAY)
    p.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    env.db.flush()
    r = env.api.post(f"/v1/trips/{t['id']}/proposals/{p.id}/accept", headers=h)
    assert r.status_code == 409 and r.json()["code"] == "proposal_gone"


def test_unknown_proposals_and_trips_are_404(env):  # noqa: F811
    t, h = make_trip(env, ["clear", "clear", "clear"])
    assert env.api.post(f"/v1/trips/{t['id']}/proposals/{uuid.uuid4()}/accept", headers=h
                        ).status_code == 404
    assert env.api.post(f"/v1/trips/{t['id']}/proposals/not-a-uuid/decline", headers=h
                        ).status_code == 404


def test_a_small_change_or_a_first_look_proposes_nothing(env):  # noqa: F811
    t, h = make_trip(env, ["clear", "clear", "clear"])
    new_forecast(env, "cloudy", "cloudy", "cloudy")  # a drop, but no day to trade with
    assert adapt.evaluate_trip(env.db, fresh(env, t), deps(env), TODAY) == []
    # a trip made before baselines existed gets one now and is not judged on it
    trip = fresh(env, t)
    for d in trip.day_plans:
        d.weather_score = None
    env.db.flush()
    new_forecast(env, "rain", "clear", "clear")
    assert adapt.evaluate_trip(env.db, fresh(env, t), deps(env), TODAY) == []
    assert all(d.weather_score is not None for d in fresh(env, t).day_plans)


def test_a_day_under_way_is_never_proposed_for_a_swap(env):  # noqa: F811
    t, h = swap_scenario(env)
    trip = fresh(env, t)
    trip.day_plans[0].items[0].status = ItemStatus.visited
    env.db.flush()
    assert adapt.evaluate_trip(env.db, fresh(env, t), deps(env), TODAY) == []


def test_apply_forecast_never_moves_the_plan_or_its_version(env):  # noqa: F811
    t, h = make_trip(env, ["clear", "clear", "clear"])
    trip = fresh(env, t)
    versions = [d.version for d in trip.day_plans]
    new_forecast(env, "storm", "rain", "heat")
    trip = fresh(env, t)
    assert [d.weather["condition"] for d in trip.day_plans] == ["storm", "rain", "heat"]
    assert [d.version for d in trip.day_plans] == versions
    assert all(d.weather_checked_at is not None for d in trip.day_plans)


# --- trigger 3: a storm over the mountains -------------------------------------------------------


def storm_scenario(env):  # noqa: F811
    env.w["charyn"].altitude_m = 600
    env.db.flush()
    charyn = place_cell(CFG, to_place_info(env.w["charyn"])).key
    t, h = make_trip(env, ["clear", "clear", "clear"], place_ids=[env.w["charyn"].id])
    assert t["days"][1]["is_excursion"]  # the middle day: never the first or the last
    add_places(env, CITY_SIGHTS)
    stormy = {d: typical_day(Condition.storm if d == dates(3)[1] else Condition.clear)
              for d in dates(3)}
    new_forecast(env, "clear", "clear", "clear", cells={charyn: stormy})
    return t, h


def test_a_storm_over_a_mountain_trip_is_a_warning_and_an_offer_to_take_it_out(env):  # noqa: F811
    t, h = storm_scenario(env)
    trip = fresh(env, t)
    made = adapt.evaluate_trip(env.db, trip, deps(env), TODAY)
    # no swap can save it: the other two days are the first and the last
    assert [p.kind for p in made] == [ProposalKind.remove_excursion]
    assert made[0].payload["place_id"] == env.w["charyn"].id
    trip = fresh(env, t)
    assert trip.day_plans[1].is_excursion  # still in the plan: only a proposal
    warnings = [w for w in trip.warnings if w["code"] == "excursion_storm"]
    assert [w["params"]["day"] for w in warnings] == [1]
    r = env.api.get(f"/v1/trips/{t['id']}", headers=h)
    assert any("storm" in w["message"].lower() for w in r.json()["warnings"])


def test_accepting_takes_the_mountain_trip_out_and_fills_the_day_in_the_city(env):  # noqa: F811
    t, h = storm_scenario(env)
    (p,) = adapt.evaluate_trip(env.db, fresh(env, t), deps(env), TODAY)
    out = env.api.get(f"/v1/trips/{t['id']}/proposals", headers=h).json()["items"][0]
    assert out["kind"] == "remove_excursion" and out["place"]["slug"] == "charyn"
    assert "storm" in out["title"].lower()
    r = env.api.post(f"/v1/trips/{t['id']}/proposals/{p.id}/accept", headers=h)
    assert r.status_code == 200, r.text
    day = r.json()["days"][1]
    assert day["is_excursion"] is False and day["items"]
    assert "charyn" not in {i["place"]["slug"] for d in r.json()["days"] for i in d["items"]}
    assert not any(w["code"] == "excursion_storm" for w in r.json()["warnings"])


def test_a_storm_that_a_swap_can_dodge_proposes_the_swap(env):  # noqa: F811
    env.w["charyn"].altitude_m = 600
    env.db.flush()
    charyn = place_cell(CFG, to_place_info(env.w["charyn"])).key
    t, h = make_trip(env, ["clear"] * 5, place_ids=[env.w["charyn"].id])
    ex = next(d for d in t["days"] if d["is_excursion"])["index"]
    days = dates(5)
    stormy = {d: typical_day(Condition.storm if i == ex else Condition.clear)
              for i, d in enumerate(days)}
    new_forecast(env, *["clear"] * 5, cells={charyn: stormy})
    made = adapt.evaluate_trip(env.db, fresh(env, t), deps(env), TODAY)
    assert [p.kind for p in made] == [ProposalKind.swap_days]
    assert made[0].payload["reason"] == "storm"
    r = env.api.post(f"/v1/trips/{t['id']}/proposals/{made[0].id}/accept", headers=h)
    assert r.status_code == 200, r.text
    moved = next(d for d in r.json()["days"] if d["is_excursion"])
    assert moved["index"] != ex and moved["index"] not in (0, 4)


# --- trigger 2: rain now, next point outdoors ----------------------------------------------------


def today_trip(env):  # noqa: F811
    """A trip that starts today, with the first outdoor point as its next one."""
    t, h = make_trip(env, ["clear", "clear", "clear"], start=0)
    add_places(env, INDOOR)
    trip = fresh(env, t)
    day = trip.day_plans[0]
    nxt = next(i for i in day.items if i.place.weather_type.value == "outdoor")
    for i in day.items:
        if i.position < nxt.position:
            i.status = ItemStatus.visited  # already done: `nxt` is the next point
    env.db.flush()
    return t, h, nxt.id


NOW = datetime.combine(TODAY, time(14, 0), tzinfo=ALMATY)


class _FrozenDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW.astimezone(tz) if tz is not None else NOW.replace(tzinfo=None)


@pytest.fixture
def frozen_clock(monkeypatch):
    """The API reads the real clock: pin it to NOW, or a "rain now" proposal made at 14:00
    has expired (banner_ttl_min) whenever the suite runs after 17:00 in Almaty."""
    import app.api.weather as weather_api
    from app.services import plan_edit

    monkeypatch.setattr(adapt, "datetime", _FrozenDatetime)
    monkeypatch.setattr(plan_edit, "datetime", _FrozenDatetime)
    monkeypatch.setattr(weather_api, "now_almaty", lambda: NOW)


def current(env, condition, *, fetched=None, cell=None):  # noqa: F811
    """The 30-minute job: current weather saved for every cell."""
    provider = FakeWeather(current={
        c.key: typical_hour(Condition(condition), NOW.replace(tzinfo=None))
        for c in store.active_cells(env.db, CFG)} if cell is None else cell)
    store.refresh(env.db, provider, CFG, SnapshotKind.current, TODAY, fetched or NOW)


@pytest.mark.usefixtures("frozen_clock")
def test_rain_over_the_next_outdoor_point_offers_indoor_places_close_by(env):  # noqa: F811
    t, h, item_id = today_trip(env)
    current(env, "rain")
    p = adapt.evaluate_rain_now(env.db, fresh(env, t), deps(env), NOW)
    assert p is not None and p.kind is ProposalKind.indoor_alternative
    assert p.payload["item_id"] == item_id and 1 <= len(p.payload["alternatives"]) <= 3
    r = env.api.get(f"/v1/trips/{t['id']}/proposals", headers=h)
    (out,) = r.json()["items"]
    assert out["kind"] == "indoor_alternative" and out["item_id"] == item_id
    assert out["place"]["weather_type"] == "outdoor"
    assert out["alternatives"] and all(a["weather_type"] == "indoor" for a in out["alternatives"])
    assert out["condition"] == "rain" and "raining" in out["title"]
    # asking again does not pile up suggestions
    again = adapt.evaluate_rain_now(env.db, fresh(env, t), deps(env), NOW)
    assert again is not None and again.id == p.id
    assert len(adapt.open_proposals(env.db, uuid.UUID(t["id"]))) == 1


@pytest.mark.usefixtures("frozen_clock")
def test_accepting_puts_the_chosen_indoor_place_in_the_plan(env):  # noqa: F811
    t, h, item_id = today_trip(env)
    current(env, "rain")
    p = adapt.evaluate_rain_now(env.db, fresh(env, t), deps(env), NOW)
    chosen = p.payload["alternatives"][-1]
    r = env.api.post(f"/v1/trips/{t['id']}/proposals/{p.id}/accept", headers=h,
                     json={"alternative_place_id": chosen})
    assert r.status_code == 200, r.text
    ids = {i["place"]["id"] for i in r.json()["days"][0]["items"]}
    assert chosen in ids
    assert p.payload["place_id"] not in ids  # the outdoor point is gone from the day
    swapped = next(i for i in r.json()["days"][0]["items"] if i["id"] == item_id)
    assert swapped["place"]["id"] == chosen and swapped["place"]["weather_type"] == "indoor"


@pytest.mark.usefixtures("frozen_clock")
def test_a_place_that_was_not_offered_is_refused(env):  # noqa: F811
    t, h, _ = today_trip(env)
    current(env, "rain")
    p = adapt.evaluate_rain_now(env.db, fresh(env, t), deps(env), NOW)
    bad = env.api.post(f"/v1/trips/{t['id']}/proposals/{p.id}/accept", headers=h,
                       json={"alternative_place_id": env.w["mega"].id})
    assert bad.status_code == 409 and bad.json()["code"] == "bad_request"
    assert env.db.get(PlanProposal, p.id).status is ProposalStatus.proposed  # still open


@pytest.mark.usefixtures("frozen_clock")
def test_the_suggestion_goes_away_when_the_rain_stops(env):  # noqa: F811
    t, h, _ = today_trip(env)
    current(env, "rain")
    p = adapt.evaluate_rain_now(env.db, fresh(env, t), deps(env), NOW)
    assert p is not None
    current(env, "clear")
    assert adapt.evaluate_rain_now(env.db, fresh(env, t), deps(env), NOW) is None
    assert env.db.get(PlanProposal, p.id).status is ProposalStatus.expired
    assert env.api.get(f"/v1/trips/{t['id']}/proposals", headers=h).json()["items"] == []


@pytest.mark.usefixtures("frozen_clock")
def test_no_suggestion_without_fresh_weather_or_when_the_next_point_is_indoors(env):  # noqa: F811
    t, h, item_id = today_trip(env)
    old = NOW - timedelta(hours=3)
    current(env, "rain", fetched=old)  # the reading is three hours old
    assert adapt.evaluate_rain_now(env.db, fresh(env, t), deps(env), NOW) is None
    # the next point is indoors: rain does not matter
    trip = fresh(env, t)
    row = next(i for i in trip.day_plans[0].items if i.id == item_id)
    row.place.weather_type = type(row.place.weather_type)("indoor")
    env.db.flush()
    current(env, "rain")
    assert adapt.evaluate_rain_now(env.db, fresh(env, t), deps(env), NOW) is None


@pytest.mark.usefixtures("frozen_clock")
def test_other_days_are_not_checked_for_rain_now(env):  # noqa: F811
    t, h = make_trip(env, ["clear", "clear", "clear"], start=1)  # starts tomorrow
    current(env, "rain")
    assert adapt.evaluate_rain_now(env.db, fresh(env, t), deps(env), NOW) is None


# --- the evening push ----------------------------------------------------------------------------


def test_a_saved_trip_gets_the_evening_push_once(env):  # noqa: F811
    u = user(env.db)
    u.apns_token = "ab" * 32
    env.db.flush()
    t, h = swap_scenario(env, user_=u)
    made = adapt.evaluate_trip(env.db, fresh(env, t), deps(env), TODAY)
    sender = ConsolePush()
    assert adapt.notify(env.db, made, sender, TODAY) == 1
    (token, title, body, data), = sender.sent
    assert token == "ab" * 32 and "swap day 1 and day 2" in body.lower()
    assert data["proposal_id"] == str(made[0].id) and data["trip_id"] == t["id"]
    assert data["kind"] == "swap_days" and made[0].notified_at is not None
    assert adapt.notify(env.db, made, sender, TODAY) == 0  # not twice


def test_no_push_for_anonymous_trips_or_users_without_a_token(env):  # noqa: F811
    t, _ = swap_scenario(env)
    made = adapt.evaluate_trip(env.db, fresh(env, t), deps(env), TODAY)
    sender = ConsolePush()
    assert adapt.notify(env.db, made, sender, TODAY) == 0 and sender.sent == []
    assert made[0].notified_at is None


def test_a_dead_token_is_forgotten(env):  # noqa: F811
    u = user(env.db, "dead@example.com")
    u.apns_token = "cd" * 32
    env.db.flush()
    t, _ = swap_scenario(env, user_=u)
    made = adapt.evaluate_trip(env.db, fresh(env, t), deps(env), TODAY)

    class Dead:
        def send(self, *a, **k):
            return "invalid"

    assert adapt.notify(env.db, made, Dead(), TODAY) == 0
    assert env.db.get(type(u), u.id).apns_token is None and made[0].notified_at is None


def test_the_russian_push_is_in_russian(env):  # noqa: F811
    u = user(env.db, "ru@example.com")
    u.apns_token = "ef" * 32
    env.db.flush()
    t, _ = make_trip(env, ["clear", "rain", "clear", "clear"], user_=u, language="ru")
    new_forecast(env, "rain", "clear", "clear", "clear")
    made = adapt.evaluate_trip(env.db, fresh(env, t), deps(env), TODAY)
    sender = ConsolePush()
    adapt.notify(env.db, made, sender, TODAY)
    assert sender.sent[0][2].startswith("Завтра дождь — поменять день 1 и день 2")


# --- the push token endpoints --------------------------------------------------------------------


def test_push_token_is_set_moved_and_cleared(env):  # noqa: F811
    a, b = user(env.db, "a@example.com"), user(env.db, "b@example.com")
    token = "AB" * 32
    assert env.api.put("/v1/me/push-token", json={"token": token}).status_code == 401
    assert env.api.put("/v1/me/push-token", json={"token": token}, headers=auth(a)
                       ).status_code == 204
    assert a.apns_token == token.lower()
    # the same phone, another account: the token follows the new owner
    assert env.api.put("/v1/me/push-token", json={"token": token}, headers=auth(b)
                       ).status_code == 204
    env.db.refresh(a)
    assert a.apns_token is None and b.apns_token == token.lower()
    assert env.api.delete("/v1/me/push-token", headers=auth(b)).status_code == 204
    env.db.refresh(b)
    assert b.apns_token is None
    assert env.api.put("/v1/me/push-token", json={"token": "short"}, headers=auth(a)
                       ).status_code == 422


# --- best time to visit --------------------------------------------------------------------------


def hourly_for(day: date, spec: dict[int, str]) -> list[HourWeather]:
    return [HourWeather(datetime(day.year, day.month, day.day, h),
                        Condition(spec.get(h, "clear")), 18.0, 5.0, 3.0) for h in range(0, 24)]


def test_best_time_for_a_place_without_a_trip_looks_at_the_next_week(env):  # noqa: F811
    d = dates(4, start=0)
    daily = {d[0]: typical_day(Condition.rain), d[1]: typical_day(Condition.clear),
             d[2]: typical_day(Condition.clear), d[3]: typical_day(Condition.cloudy)}
    provider = FakeWeather(daily, hourly={c.key: hourly_for(d[1], {h: "rain" for h in range(8, 13)})
                                          for c in store.active_cells(env.db, CFG)})
    now = datetime.now(UTC)
    store.refresh(env.db, provider, CFG, SnapshotKind.daily, TODAY, now)
    store.refresh(env.db, provider, CFG, SnapshotKind.hourly, TODAY, now)
    slug = env.w["panfilov"]
    r = env.api.get(f"/v1/places/{slug.id}/best-time")
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["forecast"] is True and out["from_trip"] is False
    assert out["best_day"]["date"] == d[1].isoformat() and out["best_day"]["condition"] == "clear"
    assert out["hours"]["source"] == "hourly" and out["hours"]["start_minute"] >= 13 * 60
    assert len(out["days"]) == 4


def test_best_time_inside_a_trip_uses_the_trips_days_and_names_the_day(env):  # noqa: F811
    t, h = make_trip(env, ["clear", "clear", "clear"])
    new_forecast(env, "rain", "clear", "rain")
    r = env.api.get(f"/v1/places/{env.w['panfilov'].id}/best-time", params={"trip_id": t["id"]},
                    headers=h)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["from_trip"] is True and out["best_day"]["day_index"] == 1
    assert [d["day_index"] for d in out["days"]] == [0, 1, 2]
    # without access to the trip the call is a 404, not somebody else's plan
    assert env.api.get(f"/v1/places/{env.w['panfilov'].id}/best-time",
                       params={"trip_id": t["id"]}).status_code == 404


def test_best_time_warns_about_the_mountains_in_the_trip_language(env):  # noqa: F811
    env.w["medeu"].altitude_m = 1700
    env.db.flush()
    cell = place_cell(CFG, to_place_info(env.w["medeu"]))
    stormy = DayWeather("forecast", Condition.storm, 12, -12, 90, 16, 95)
    store.refresh(env.db, FakeWeather({d: stormy for d in dates(3, start=0)}), CFG,
                  SnapshotKind.daily, TODAY, datetime.now(UTC))
    assert cell.key in store.load_daily(env.db)
    r = env.api.get(f"/v1/places/{env.w['medeu'].id}/best-time", params={"lang": "ru"})
    codes = [w["code"] for w in r.json()["best_day"]["warnings"]]
    assert codes == ["storm", "wind", "cold"]
    assert r.json()["best_day"]["warnings"][0]["text"].startswith("Обещают грозу")


def test_best_time_without_a_forecast_says_so(env):  # noqa: F811
    r = env.api.get(f"/v1/places/{env.w['panfilov'].id}/best-time")
    assert r.status_code == 200
    assert r.json() == {"best_day": None, "hours": None, "days": [], "from_trip": False,
                        "forecast": False}
    assert env.api.get("/v1/places/999999/best-time").status_code == 404
    assert env.api.get(f"/v1/places/{env.w['draft'].id}/best-time").status_code == 404


# --- storing and loading snapshots ---------------------------------------------------------------


def test_refresh_keeps_one_snapshot_per_cell_and_kind(env):  # noqa: F811
    now = datetime.now(UTC)
    store.refresh(env.db, FakeWeather(forecast("rain", "clear")), CFG, SnapshotKind.daily,
                  TODAY, now)
    store.refresh(env.db, FakeWeather(forecast("clear", "clear")), CFG, SnapshotKind.daily,
                  TODAY, now)
    keys = [c.key for c in store.active_cells(env.db, CFG)]
    got = store.load_daily(env.db, keys)
    assert set(got) == set(keys)
    assert got[keys[0]][dates(2)[0]].condition is Condition.clear  # the second refresh replaced it
    assert env.db.query(PlanProposal).count() == 0


def test_a_failed_refresh_keeps_the_previous_snapshot(env):  # noqa: F811
    now = datetime.now(UTC)
    store.refresh(env.db, FakeWeather(forecast("rain")), CFG, SnapshotKind.daily, TODAY, now)
    ok = store.refresh(env.db, FakeWeather({}, ok=False, cells={}), CFG, SnapshotKind.daily,
                       TODAY, now)
    assert ok is False
    key = city_cell(CFG).key
    assert store.load_daily(env.db, [key])[key][dates(1)[0]].condition is Condition.rain


def test_active_cells_cover_the_city_and_every_published_place(env):  # noqa: F811
    env.w["medeu"].altitude_m = 1700
    env.w["charyn"].altitude_m = 600
    env.db.flush()
    keys = {c.key for c in store.active_cells(env.db, CFG)}
    assert city_cell(CFG).key in keys
    assert place_cell(CFG, to_place_info(env.w["medeu"])).key in keys
    assert place_cell(CFG, to_place_info(env.w["charyn"])).key in keys
    published, by_id = load_places(env.db, fresh(env, make_trip(env, ["clear"] * 3)[0]))
    assert published and by_id


def test_models_enforce_their_enums(env):  # noqa: F811
    from sqlalchemy.exc import IntegrityError

    t, _ = make_trip(env, ["clear"] * 3)
    from sqlalchemy import text

    sql = text("INSERT INTO plan_proposals (id, trip_id, kind, status, payload) "
               "VALUES (:id, :trip, :kind, :status, '{}'::jsonb)")
    row = {"id": uuid.uuid4(), "trip": uuid.UUID(t["id"]), "kind": "swap_days",
           "status": "proposed"}
    env.db.execute(sql, row)
    for bad in ({"kind": "nonsense"}, {"status": "maybe"}):
        with pytest.raises(IntegrityError), env.db.begin_nested():
            env.db.execute(sql, {**row, "id": uuid.uuid4(), **bad})
    assert Trip and DayPlan and Place and PlanItem and day_weather_to_dict  # imports used
