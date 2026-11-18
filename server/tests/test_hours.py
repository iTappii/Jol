from datetime import datetime

import pytest

from app.domain.hours import (
    ALMATY,
    HoursParseError,
    Interval,
    is_open_at,
    is_open_now,
    next_change,
    parse_opening_hours,
)


def at(day: int, hh: int, mm: int = 0) -> datetime:
    """2026-11-16 is a Monday; day 0 = Monday."""
    return datetime(2026, 11, 16 + day, hh, mm, tzinfo=ALMATY)


def test_24_7():
    s = parse_opening_hours("24/7")
    assert all(s[d] == [Interval(0, 1440)] for d in range(7))
    assert is_open_at(s, at(6, 3))


def test_weekdays_and_weekend():
    s = parse_opening_hours("Mo-Fr 09:00-18:00; Sa,Su 10:00-16:00")
    assert is_open_at(s, at(0, 9))
    assert not is_open_at(s, at(0, 18))
    assert is_open_at(s, at(5, 15, 59))
    assert not is_open_at(s, at(6, 9, 59))


def test_later_rule_overrides_and_off():
    s = parse_opening_hours("Mo-Su 10:00-19:00; Mo off")
    assert s[0] == []
    assert not is_open_at(s, at(0, 12))
    assert is_open_at(s, at(1, 12))


def test_split_day_and_lunch_break():
    s = parse_opening_hours("Tu-Su 10:00-13:00,14:00-19:00")
    assert is_open_at(s, at(2, 12, 30))
    assert not is_open_at(s, at(2, 13, 30))


def test_after_midnight_no_days():
    s = parse_opening_hours("18:00-02:00")
    assert is_open_at(s, at(4, 23))
    assert is_open_at(s, at(5, 1, 30))  # Saturday 01:30 belongs to Friday's interval
    assert not is_open_at(s, at(5, 2))


def test_wraparound_day_range_and_ph_ignored():
    s = parse_opening_hours("Sa-Mo 10:00-24:00; PH off")
    assert s[5] and s[6] and s[0]
    assert s[1] == []
    assert is_open_at(s, at(0, 23, 59))


@pytest.mark.parametrize("bad", ["May-Sep 10:00-18:00", "sunrise-sunset", "Mo 9-18", ""])
def test_unsupported(bad):
    with pytest.raises(HoursParseError):
        parse_opening_hours(bad)


def test_is_open_now_unknown():
    assert is_open_now(None) is None
    assert is_open_now("sunrise-sunset") is None
    assert is_open_now("24/7", at(0, 0)) is True


def test_next_change():
    s = parse_opening_hours("Mo-Fr 09:00-18:00")
    assert next_change(s, at(0, 10, 7)) == at(0, 18)
    assert next_change(s, at(4, 19)) == at(7, 9)  # Friday evening -> next Monday 09:00
