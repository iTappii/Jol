"""Phase 4 services without a database: Open-Meteo by cell (daily / hourly / current), the staging
override file, APNs and the scheduler registration."""

import json
from datetime import date, datetime

import httpx
import pytest
from apscheduler.schedulers.background import BackgroundScheduler

from app.core.config import Settings
from app.domain.trip.config import get_route_config
from app.domain.trip.types import Condition
from app.domain.trip.weather import Cell, cell_for
from app.services.open_meteo import (
    OpenMeteo,
    OverrideWeather,
    build_weather_provider,
)
from app.services.push import ApnsPush, ConsolePush, build_push
from app.services.weather_jobs import register

CFG = get_route_config()
SETTINGS = Settings(environment="test")
TODAY = date(2026, 6, 1)
CITY = Cell("43.25:77.00:800", 43.25, 77.0, 800)
SHYM = cell_for(CFG, 43.128, 77.081, 2260)


def client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def daily_block(prob, days=2):
    return {"daily": {
        "time": [f"2026-06-0{i + 2}" for i in range(days)],
        "weather_code": [61 if prob > 50 else 1] * days, "temperature_2m_max": [15.0] * days,
        "temperature_2m_min": [8.0] * days, "precipitation_probability_max": [prob] * days,
        "wind_speed_10m_max": [4.0] * days, "wind_gusts_10m_max": [8.0] * days,
    }}


def test_daily_by_cell_asks_for_every_cell_with_its_altitude_in_one_request():
    seen = []

    def handler(request: httpx.Request):
        seen.append(dict(request.url.params))
        return httpx.Response(200, json=[daily_block(5), daily_block(90)])  # a list: 2 places

    got, ok = OpenMeteo(SETTINGS, CFG, client(handler)).daily_cells([CITY, SHYM], TODAY)
    assert ok and len(seen) == 1
    q = seen[0]
    assert q["latitude"] == f"{CITY.lat},{SHYM.lat}" and q["elevation"] == "800,2400"
    assert q["forecast_days"] == "14" and q["timezone"] == "Asia/Almaty"
    assert got[CITY.key][date(2026, 6, 2)].condition is Condition.clear
    assert got[SHYM.key][date(2026, 6, 2)].condition is Condition.rain  # the mountain is wet


def test_a_single_cell_answer_is_an_object_not_a_list():
    got, ok = OpenMeteo(SETTINGS, CFG, client(
        lambda r: httpx.Response(200, json=daily_block(5)))).daily_cells([CITY], TODAY)
    assert ok and CITY.key in got


def test_a_wrong_number_of_answers_is_a_failure_not_a_guess():
    got, ok = OpenMeteo(SETTINGS, CFG, client(
        lambda r: httpx.Response(200, json=[daily_block(5)]))).daily_cells([CITY, SHYM], TODAY)
    assert not ok and got == {}


def test_cells_are_requested_in_chunks_and_a_failed_chunk_does_not_lose_the_rest(monkeypatch):
    monkeypatch.setattr("app.services.open_meteo.CHUNK", 2)
    cells = [Cell(f"k{i}", 43.0 + i, 77.0, 800) for i in range(5)]
    calls = []

    def handler(request: httpx.Request):
        calls.append(request.url.params["latitude"])
        if len(calls) == 2:
            return httpx.Response(503)
        n = len(request.url.params["latitude"].split(","))
        return httpx.Response(200, json=[daily_block(5)] * n if n > 1 else daily_block(5))

    got, ok = OpenMeteo(SETTINGS, CFG, client(handler)).daily_cells(cells, TODAY)
    assert len(calls) == 3 and not ok
    assert set(got) == {"k0", "k1", "k4"}  # the second chunk (k2, k3) failed


def test_hourly_and_current_blocks():
    hourly = {"hourly": {
        "time": ["2026-06-02T09:00", "2026-06-02T10:00"], "weather_code": [0, 63],
        "temperature_2m": [15.0, 14.0], "precipitation_probability": [5, 90],
        "wind_speed_10m": [2.0, 3.0], "wind_gusts_10m": [4.0, 6.0]}}
    got, ok = OpenMeteo(SETTINGS, CFG, client(lambda r: httpx.Response(200, json=hourly))
                        ).hourly_cells([CITY], TODAY)
    assert ok and [h.condition for h in got[CITY.key]] == [Condition.clear, Condition.rain]
    cur = {"current": {"time": "2026-06-02T09:15", "temperature_2m": 9.0, "weather_code": 61,
                       "precipitation": 1.2, "wind_speed_10m": 2.0, "wind_gusts_10m": 3.0}}
    got, ok = OpenMeteo(SETTINGS, CFG, client(lambda r: httpx.Response(200, json=cur))
                        ).current_cells([CITY])
    assert ok and got[CITY.key].condition is Condition.rain
    empty, ok = OpenMeteo(SETTINGS, CFG, client(lambda r: httpx.Response(200, json={}))
                          ).current_cells([CITY])
    assert ok and empty == {}  # nothing usable: no entry, not a bogus "clear"


# --- the staging override ------------------------------------------------------------------------


class Base:
    def forecast(self, start, days, today):
        return {}, True

    def daily_cells(self, cells, today):
        return {}, True

    def hourly_cells(self, cells, today):
        return {}, True

    def current_cells(self, cells):
        return {}, True


def write(tmp_path, spec) -> str:
    p = tmp_path / "override.yaml"
    p.write_text(json.dumps(spec))  # JSON is YAML
    return str(p)


def test_override_replaces_the_named_days_for_every_cell_or_one(tmp_path):
    path = write(tmp_path, {
        "daily": {"2026-06-02": "rain"},
        "by_cell": {SHYM.key: {"daily": {"2026-06-02": "storm", "2026-06-03": "frost"},
                               "current": "storm"}},
        "current": "rain",
    })
    ow = OverrideWeather(Base(), path)
    daily, _ = ow.daily_cells([CITY, SHYM], TODAY)
    assert daily[CITY.key][date(2026, 6, 2)].condition is Condition.rain
    assert date(2026, 6, 3) not in daily[CITY.key]  # only what the file names
    assert daily[SHYM.key][date(2026, 6, 2)].condition is Condition.storm
    assert daily[SHYM.key][date(2026, 6, 3)].condition is Condition.frost
    now, _ = ow.current_cells([CITY, SHYM])
    assert now[CITY.key].condition is Condition.rain and now[SHYM.key].condition is Condition.storm
    city, _ = ow.forecast(date(2026, 6, 1), 3, TODAY)
    assert city == {date(2026, 6, 2): city[date(2026, 6, 2)]}
    assert city[date(2026, 6, 2)].condition is Condition.rain
    hours, _ = ow.hourly_cells([CITY], TODAY)
    assert {h.condition for h in hours[CITY.key] if h.at.date() == date(2026, 6, 2)} == {
        Condition.rain}


def test_the_override_is_never_used_in_production(tmp_path):
    path = write(tmp_path, {"current": "storm"})
    prod = Settings(environment="production", secret_key="x" * 40, weather_override_file=path)
    assert isinstance(build_weather_provider(prod, CFG), OpenMeteo)
    stage = Settings(environment="staging", secret_key="x" * 40, weather_override_file=path)
    assert isinstance(build_weather_provider(stage, CFG), OverrideWeather)
    assert isinstance(build_weather_provider(SETTINGS, CFG), OpenMeteo)


# --- push ----------------------------------------------------------------------------------------


def test_without_an_apns_key_pushes_are_only_logged():
    assert isinstance(build_push(SETTINGS), ConsolePush)
    sender = ConsolePush()
    assert sender.send("t" * 64, "title", "body", {"a": 1}) == "ok"
    assert sender.sent == [("t" * 64, "title", "body", {"a": 1})]


def _ec_key() -> str:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    return key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption()).decode()


def apns(handler, *, sandbox=False):
    s = Settings(environment="test", apns_key=_ec_key(), apns_key_id="KEY123",
                 apns_team_id="TEAM123", apns_topic="kz.jol.app", apns_sandbox=sandbox)
    return ApnsPush(s, client(handler))


def test_apns_sends_the_alert_with_a_signed_provider_token():
    import jwt

    seen = {}

    def handler(request: httpx.Request):
        seen["url"], seen["headers"] = str(request.url), request.headers
        seen["body"] = json.loads(request.content)
        return httpx.Response(200)

    sender = apns(handler)
    assert sender.send("ab" * 32, "JoL", "Rain tomorrow", {"proposal_id": "p1", "trip_id": "t1"}
                       ) == "ok"
    assert seen["url"] == f"https://api.push.apple.com/3/device/{'ab' * 32}"
    h = seen["headers"]
    assert h["apns-topic"] == "kz.jol.app" and h["apns-push-type"] == "alert"
    token = h["authorization"].removeprefix("bearer ")
    header = jwt.get_unverified_header(token)
    assert header["alg"] == "ES256" and header["kid"] == "KEY123"
    assert jwt.decode(token, options={"verify_signature": False})["iss"] == "TEAM123"
    body = seen["body"]
    assert body["aps"]["alert"] == {"title": "JoL", "body": "Rain tomorrow"}
    assert body["proposal_id"] == "p1" and body["aps"]["thread-id"] == "t1"
    assert sender._token() == token  # cached: one provider token for many pushes


def test_apns_sandbox_host_and_dead_tokens():
    seen = []
    sender = apns(lambda r: (seen.append(str(r.url)), httpx.Response(
        400, json={"reason": "BadDeviceToken"}))[1], sandbox=True)
    assert sender.send("cd" * 32, "t", "b", {}) == "invalid"
    assert seen[0].startswith("https://api.sandbox.push.apple.com/")
    assert apns(lambda r: httpx.Response(410, json={"reason": "Unregistered"})
                ).send("ef" * 32, "t", "b", {}) == "invalid"
    assert apns(lambda r: httpx.Response(429, json={"reason": "TooManyRequests"})
                ).send("ef" * 32, "t", "b", {}) == "failed"  # worth another try, keep the token

    def down(_request):
        raise httpx.ConnectError("no route")

    assert apns(down).send("ef" * 32, "t", "b", {}) == "failed"


# --- the scheduler -------------------------------------------------------------------------------


def test_weather_jobs_run_at_the_times_of_the_ssot():
    sched = BackgroundScheduler(timezone="Asia/Almaty")
    register(sched, "Asia/Almaty")
    jobs = {j.id: j for j in sched.get_jobs()}
    assert set(jobs) == {"weather_current", "weather_hourly", "weather_daily"}
    assert jobs["weather_current"].trigger.interval.total_seconds() == 30 * 60
    assert jobs["weather_hourly"].trigger.interval.total_seconds() == 3 * 3600
    daily = jobs["weather_daily"].trigger
    fields = {f.name: str(f) for f in daily.fields}
    assert fields["hour"] == "21" and fields["minute"] == "0"
    assert str(daily.timezone) == "Asia/Almaty"


@pytest.mark.parametrize("kind", ["current", "hourly", "daily"])
def test_override_hourly_is_sorted_and_whole_days(tmp_path, kind):
    # smoke: the three provider methods all accept the same cells list
    ow = OverrideWeather(Base(), write(tmp_path, {"daily": {TODAY.isoformat(): "rain"}}))
    if kind == "current":
        assert ow.current_cells([CITY]) == ({}, True)
    elif kind == "hourly":
        hours, _ = ow.hourly_cells([CITY], TODAY)
        assert len(hours[CITY.key]) == 24
        assert hours[CITY.key] == sorted(hours[CITY.key], key=lambda h: h.at)
        assert hours[CITY.key][0].at == datetime(2026, 6, 1, 0)
    else:
        assert ow.daily_cells([CITY], TODAY)[0][CITY.key][TODAY].condition is Condition.rain
