"""Open-Meteo, Nominatim and OSRM clients against httpx's mock transport (no real network)."""

from datetime import date

import httpx

from app.core.config import Settings
from app.domain.trip.config import get_route_config
from app.domain.trip.types import Condition, Point
from app.services.geocode import Nominatim
from app.services.open_meteo import OpenMeteo
from app.services.osrm import OsrmMetrics

CFG = get_route_config()
SETTINGS = Settings(environment="test")
TODAY = date(2026, 6, 1)


def client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def meteo_payload(days):
    return {"daily": {
        "time": [d.isoformat() for d in days],
        "weather_code": [61] * len(days), "temperature_2m_max": [15.0] * len(days),
        "temperature_2m_min": [8.0] * len(days),
        "precipitation_probability_max": [90] * len(days),
        "wind_speed_10m_max": [4.0] * len(days), "wind_gusts_10m_max": [8.0] * len(days),
    }}


def test_open_meteo_requests_only_the_forecast_window():
    seen = {}

    def handler(request: httpx.Request):
        seen.update(request.url.params)
        return httpx.Response(200, json=meteo_payload([date(2026, 6, 2), date(2026, 6, 3)]))

    om = OpenMeteo(SETTINGS, CFG, client(handler))
    got, ok = om.forecast(date(2026, 6, 2), 30, TODAY)  # 30 days: only 14 are forecast
    assert ok and got[date(2026, 6, 2)].condition is Condition.rain
    assert seen["start_date"] == "2026-06-02" and seen["end_date"] == "2026-06-14"
    assert seen["timezone"] == "Asia/Almaty" and seen["wind_speed_unit"] == "ms"


def test_open_meteo_skips_the_call_beyond_the_horizon_and_for_unknown_dates():
    def boom(_request):
        raise AssertionError("must not call the network")

    om = OpenMeteo(SETTINGS, CFG, client(boom))
    assert om.forecast(date(2026, 9, 1), 5, TODAY) == ({}, True)
    assert om.forecast(None, 5, TODAY) == ({}, True)


def test_open_meteo_failure_reports_not_ok():
    om = OpenMeteo(SETTINGS, CFG, client(lambda r: httpx.Response(503)))
    assert om.forecast(date(2026, 6, 2), 3, TODAY) == ({}, False)

    def broken(_request):
        raise httpx.ConnectError("no route")

    assert OpenMeteo(SETTINGS, CFG, client(broken)).forecast(date(2026, 6, 2), 3, TODAY) == (
        {}, False)
    garbage = OpenMeteo(SETTINGS, CFG, client(lambda r: httpx.Response(200, text="<html>")))
    assert garbage.forecast(date(2026, 6, 2), 3, TODAY) == ({}, False)


def test_nominatim_returns_a_point_and_sends_a_user_agent():
    seen = {}

    def handler(request: httpx.Request):
        seen["ua"] = request.headers["user-agent"]
        seen["q"] = request.url.params["q"]
        seen["cc"] = request.url.params["countrycodes"]
        return httpx.Response(200, json=[{"lat": "43.25", "lon": "76.95"}])

    point = Nominatim(SETTINGS, client(handler)).locate("Abay 10, Almaty")
    assert point == Point(43.25, 76.95)
    assert seen["q"] == "Abay 10, Almaty" and seen["cc"] == "kz" and "JoL" in seen["ua"]


def test_nominatim_no_result_or_error_is_none():
    assert Nominatim(SETTINGS, client(lambda r: httpx.Response(200, json=[]))).locate("x") is None
    assert Nominatim(SETTINGS, client(lambda r: httpx.Response(500))).locate("x") is None


A, B, C = Point(43.20, 76.90), Point(43.25, 76.95), Point(43.30, 77.00)


def osrm_handler(request: httpx.Request):
    foot = "/table/v1/foot/" in request.url.path
    n = request.url.path.rsplit("/", 1)[-1].count(";") + 1
    # i -> j: 1000*|i-j| m; car 60 s per km, foot 720 s per km
    dist = [[1000.0 * abs(i - j) for j in range(n)] for i in range(n)]
    per_km = 720 if foot else 60
    dur = [[per_km * abs(i - j) * 1.0 for j in range(n)] for i in range(n)]
    return httpx.Response(200, json={"code": "Ok", "distances": dist, "durations": dur})


def test_osrm_prefetch_uses_one_table_per_profile():
    calls = []

    def handler(request):
        calls.append(request.url.path)
        return osrm_handler(request)

    m = OsrmMetrics("http://osrm", 1.3, client=client(handler), foot_url="http://osrm-foot")
    m.prefetch([A, B, C])
    m.prefetch([A, B, C])  # cached: no new calls
    assert len(calls) == 2
    assert any("/car/" in c for c in calls) and any("/foot/" in c for c in calls)
    assert m.road_km(A, C) == 2.0
    assert m.drive_min(A, C) == 2.0 and m.walk_min(A, C) == 24.0


def test_osrm_without_a_foot_instance_never_asks_car_data_for_walking():
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return osrm_handler(request)

    m = OsrmMetrics("http://osrm", 1.3, client=client(handler))
    m.prefetch([A, B, C])
    assert len(calls) == 1 and "/car/" in calls[0]
    assert m.drive_min(A, C) == 2.0 and m.walk_min(A, C) is None


def test_osrm_falls_back_to_straight_line_when_unreachable():
    def down(_request):
        raise httpx.ConnectError("down")

    m = OsrmMetrics("http://osrm", 1.3, client=client(down))
    m.prefetch([A, B])
    assert m.drive_min(A, B) is None and m.walk_min(A, B) is None
    assert m.road_km(A, B) > 5  # straight line x 1.3, not an error
    m.prefetch([A, C])  # does not retry after the first failure
