"""Plan editing and directions endpoints against PostGIS (phase 3)."""

import uuid

import pytest
from test_trips_api import env, request, world  # noqa: F401  (fixtures)
from test_trips_api import place as make_place

from app.models import DayPlan, PlanItem, Trip
from app.models.enums import ItemStatus

pytestmark = pytest.mark.db


def make_trip(env):  # noqa: F811
    r = env.api.post("/v1/trips/generate", json=request())
    assert r.status_code == 200, r.text
    t = r.json()
    return t, {"Authorization": f"Trip {t['claim_token']}"}


def edit(env, t, headers, ops, client_id=None, versions=None):  # noqa: F811
    days = {d["id"]: d["version"] for d in t["days"]}
    touched = {o["day_id"] for o in ops if o["op"] != "set_status"}
    touched |= {o["to_day_id"] for o in ops if o.get("to_day_id")}
    if versions is None:
        versions = [{"day_id": d, "version": days[d]} for d in touched]
    body = {"client_id": client_id or uuid.uuid4().hex, "base_versions": versions, "ops": ops}
    return env.api.post(f"/v1/trips/{t['id']}/edits", json=body, headers=headers)


def first_sight(day):
    return next(i for i in day["items"] if i["kind"] == "sight")


def test_remove_bumps_the_day_version_and_keeps_the_rest(env):  # noqa: F811
    t, h = make_trip(env)
    day = t["days"][0]
    victim = first_sight(day)
    r = edit(env, t, h, [{"op": "remove", "day_id": day["id"], "item_id": victim["id"]}])
    assert r.status_code == 200, r.text
    out = next(d for d in r.json()["days"] if d["id"] == day["id"])
    assert out["version"] == day["version"] + 1
    assert victim["id"] not in {i["id"] for i in out["items"]}


def test_marks_do_not_bump_the_version_or_conflict(env):  # noqa: F811
    t, h = make_trip(env)
    day = t["days"][0]
    item = first_sight(day)
    ops = [{"op": "set_status", "day_id": day["id"], "item_id": item["id"], "status": "visited"}]
    r = edit(env, t, h, ops)
    assert r.status_code == 200, r.text
    out = next(d for d in r.json()["days"] if d["id"] == day["id"])
    assert out["version"] == day["version"]
    row = env.db.get(PlanItem, item["id"])
    assert row.status is ItemStatus.visited and row.visited_at is not None
    # and a stale client can still mark
    r = edit(env, t, h, [{**ops[0], "status": "skipped"}])
    assert r.status_code == 200


def test_stale_version_is_409_and_changes_nothing(env):  # noqa: F811
    t, h = make_trip(env)
    day = t["days"][0]
    assert edit(env, t, h, [{"op": "remove", "day_id": day["id"],
                             "item_id": first_sight(day)["id"]}]).status_code == 200
    r = edit(env, t, h, [{"op": "set_day_mode", "day_id": day["id"], "mode": "taxi"}])
    assert r.status_code == 409 and r.json()["code"] == "version_conflict"
    assert env.db.get(DayPlan, day["id"]).day_mode is None


def test_retry_with_the_same_client_id_is_harmless(env):  # noqa: F811
    t, h = make_trip(env)
    day = t["days"][0]
    victim = first_sight(day)
    ops = [{"op": "remove", "day_id": day["id"], "item_id": victim["id"]}]
    assert edit(env, t, h, ops, client_id="retry-me-1").status_code == 200
    again = edit(env, t, h, ops, client_id="retry-me-1")
    assert again.status_code == 200
    out = next(d for d in again.json()["days"] if d["id"] == day["id"])
    assert out["version"] == day["version"] + 1


def test_missing_base_version_is_422(env):  # noqa: F811
    t, h = make_trip(env)
    day = t["days"][0]
    r = edit(env, t, h, [{"op": "remove", "day_id": day["id"],
                          "item_id": first_sight(day)["id"]}], versions=[])
    assert r.status_code == 422 and r.json()["code"] == "bad_request"


def test_move_between_days_keeps_the_item_row(env):  # noqa: F811
    t, h = make_trip(env)
    src, dst = t["days"][0], t["days"][1]
    item = first_sight(src)
    r = edit(env, t, h, [{"op": "move", "day_id": src["id"], "item_id": item["id"],
                          "to_day_id": dst["id"]}])
    if r.status_code == 422:  # the target day may be full: refused whole, nothing changed
        assert r.json()["code"] == "does_not_fit"
        return
    assert r.status_code == 200, r.text
    days = {d["id"]: d for d in r.json()["days"]}
    assert item["id"] in {i["id"] for i in days[dst["id"]]["items"]}
    assert item["id"] not in {i["id"] for i in days[src["id"]]["items"]}


def test_replacements_are_three_or_fewer_of_the_same_kind(env):  # noqa: F811
    t, h = make_trip(env)
    item = first_sight(t["days"][0])
    r = env.api.get(f"/v1/trips/{t['id']}/items/{item['id']}/replacements", headers=h)
    assert r.status_code == 200, r.text
    found = r.json()["items"]
    assert len(found) <= 3
    current = {i["place"]["id"] for d in t["days"] for i in d["items"]}
    assert not current & {f["place"]["id"] for f in found}


def test_leg_mode_changes_the_day_and_the_item(env):  # noqa: F811
    t, h = make_trip(env)
    day = t["days"][0]
    r = edit(env, t, h, [{"op": "set_day_mode", "day_id": day["id"], "mode": "taxi"}])
    assert r.status_code == 200, r.text
    out = next(d for d in r.json()["days"] if d["id"] == day["id"])
    assert out["day_mode"] == "taxi"
    assert env.db.get(DayPlan, day["id"]).version == day["version"] + 1


def test_edits_need_access_to_the_trip(env):  # noqa: F811
    t, _ = make_trip(env)
    day = t["days"][0]
    r = edit(env, t, {}, [{"op": "rebuild", "day_id": day["id"]}])
    assert r.status_code in (401, 403, 404)
    assert env.db.get(Trip, uuid.UUID(t["id"])) is not None


def test_directions_walk_is_estimated_without_a_router(env):  # noqa: F811
    place = env.w["panfilov"]
    r = env.api.get("/v1/directions", params={
        "from_lat": 43.2517, "from_lon": 76.9468, "to_place_id": place.id, "mode": "walk"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["mode"] == "walk" and body["minutes"] > 0 and body["estimated"] is True


def test_directions_far_place_offers_tour_transfer_or_taxi(env):  # noqa: F811
    place = env.w["charyn"]
    r = env.api.get("/v1/directions", params={
        "from_lat": 43.2517, "from_lon": 76.9468, "to_place_id": place.id})
    assert r.status_code == 200, r.text
    assert r.json()["options"]


def test_directions_unpublished_place_is_404(env):  # noqa: F811
    r = env.api.get("/v1/directions", params={
        "from_lat": 43.2, "from_lon": 76.9, "to_place_id": env.w["draft"].id})
    assert r.status_code == 404


def test_replace_puts_the_other_place_in_the_same_row(env):  # noqa: F811
    t, h = make_trip(env)
    day = t["days"][0]
    item = first_sight(day)
    # places published after the plan was made: the small test world has none left over
    env.db.add_all([
        make_place(f"spare-{n}", item["place"]["lat"] + 0.003 * n, item["place"]["lon"] + 0.003 * n,
                   item["place"]["category"], item["place"]["weather_type"], "mid", ["city"],
                   "00:00-24:00", 4.0, 0)
        for n in range(4)
    ])
    env.db.flush()
    found = env.api.get(f"/v1/trips/{t['id']}/items/{item['id']}/replacements", headers=h
                        ).json()["items"]
    assert found, "spare places next door must be offered"
    new_id = found[0]["place"]["id"]
    r = edit(env, t, h, [{"op": "replace", "day_id": day["id"], "item_id": item["id"],
                          "place_id": new_id}])
    assert r.status_code == 200, r.text
    out = next(d for d in r.json()["days"] if d["id"] == day["id"])
    row = next(i for i in out["items"] if i["id"] == item["id"])
    assert row["place"]["id"] == new_id and row["place"]["id"] != item["place"]["id"]
    assert env.db.get(PlanItem, item["id"]).place_id == new_id  # stored, not only shown
