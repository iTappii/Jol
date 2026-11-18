from datetime import date

from trip_fixtures import CFG

from app.domain.trip.types import Condition
from app.domain.trip.weather import (
    classify,
    climate_normal,
    parse_open_meteo_daily,
    weather_for_days,
    weather_score,
)


def c(**kw):
    base = dict(t_max=20, t_min=10, precip_prob=5, wind_ms=3, gust_ms=None, code=None)
    base.update(kw)
    return classify(CFG, **base)


def test_classification_follows_the_ssot_table():
    assert c() is Condition.clear
    assert c(precip_prob=30) is Condition.cloudy
    assert c(precip_prob=20) is Condition.cloudy  # 20-50 is "облачно"
    assert c(precip_prob=51) is Condition.rain
    assert c(precip_prob=50) is Condition.cloudy  # strictly more than 50% is rain
    assert c(t_max=34) is Condition.heat
    assert c(t_max=33) is Condition.clear  # strictly above 33
    assert c(t_max=-10, t_min=-22) is Condition.frost
    assert c(wind_ms=10) is Condition.cloudy  # dry but windy is not "clear"
    assert c(code=95) is Condition.storm
    assert c(gust_ms=22) is Condition.storm


def test_precedence_storm_rain_over_heat_and_frost():
    assert c(t_max=36, precip_prob=80) is Condition.rain
    assert c(t_max=-10, t_min=-22, precip_prob=80) is Condition.rain
    assert c(t_max=36, code=96) is Condition.storm


def test_rain_code_is_used_when_there_is_no_probability():
    assert c(precip_prob=None, code=63) is Condition.rain
    assert c(precip_prob=None, code=1) is Condition.clear


def test_score_table():
    assert weather_score(CFG, Condition.clear, "outdoor") == 1.0
    assert weather_score(CFG, Condition.rain, "outdoor") == 0.1
    assert weather_score(CFG, Condition.rain, "indoor") == 1.0
    assert weather_score(CFG, Condition.storm, "outdoor") == 0.0
    assert weather_score(CFG, Condition.frost, "mixed") == 0.5
    for cond in Condition:
        for kind in ("indoor", "outdoor", "mixed"):
            assert 0 <= weather_score(CFG, cond, kind) <= 1


def test_parse_open_meteo():
    payload = {"daily": {
        "time": ["2026-06-02", "2026-06-03", "2026-06-04"],
        "weather_code": [1, 63, None],
        "temperature_2m_max": [24.1, 15.0, None],
        "temperature_2m_min": [12.0, 9.0, None],
        "precipitation_probability_max": [3, 85, None],
        "wind_speed_10m_max": [2.5, 6.0, None],
        "wind_gusts_10m_max": [6.0, 11.0, None],
    }}
    got = parse_open_meteo_daily(payload, CFG)
    assert got[date(2026, 6, 2)].condition is Condition.clear
    assert got[date(2026, 6, 3)].condition is Condition.rain
    assert date(2026, 6, 4) not in got  # empty day: caller uses climate
    assert got[date(2026, 6, 2)].source == "forecast"
    assert parse_open_meteo_daily({}, CFG) == {}
    assert parse_open_meteo_daily({"daily": {"time": ["garbage"]}}, CFG) == {}


def test_forecast_then_climate_then_unknown_dates():
    f = parse_open_meteo_daily({"daily": {
        "time": ["2026-06-02"], "temperature_2m_max": [22], "temperature_2m_min": [12],
        "precipitation_probability_max": [90], "weather_code": [61]}}, CFG)
    days = weather_for_days(CFG, date(2026, 6, 2), 3, f, today=date(2026, 6, 1))
    assert [d.source for d in days] == ["forecast", "climate", "climate"]
    assert days[0].condition is Condition.rain
    unknown = weather_for_days(CFG, None, 4, {}, today=date(2026, 7, 10))
    assert len({id(d) for d in unknown}) == 1 and unknown[0].source == "climate"


def test_every_month_has_a_climate_norm():
    for month in range(1, 13):
        w = climate_normal(CFG, month)
        assert w.source == "climate" and w.t_max is not None
