"""OSM `opening_hours` subset: parse, weekly schedule, "open now".

Supported (covers what editors type for ~150 places):
    24/7
    Mo-Fr 09:00-18:00; Sa,Su 10:00-16:00
    Tu-Su 10:00-13:00,14:00-19:00; Mo off
    18:00-02:00                       (no days = every day; past midnight allowed)
    Mo-Su 10:00-24:00; PH off         (PH rules are ignored: no holiday calendar yet)

Later rules replace earlier ones for the days they mention, as in the OSM spec.
Anything else (months, week numbers, sunrise, comments) raises `HoursParseError`; the place is
then shown without "open now" rather than with a wrong answer.
"""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ALMATY = ZoneInfo("Asia/Almaty")
DAYS = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]
_DAY_INDEX = {d: i for i, d in enumerate(DAYS)}
_TIME = re.compile(r"^(\d{1,2}):(\d{2})-(\d{1,2}):(\d{2})$")
_DAY_TOKEN = re.compile(r"^(Mo|Tu|We|Th|Fr|Sa|Su|PH)(?:-(Mo|Tu|We|Th|Fr|Sa|Su))?$")


class HoursParseError(ValueError):
    pass


@dataclass(frozen=True)
class Interval:
    """Minutes from the start of the day; `end` > 1440 means it closes after midnight."""

    start: int
    end: int

    def label(self) -> tuple[str, str]:
        return _fmt(self.start), _fmt(self.end % 1440 if self.end != 1440 else 1440)


# weekday (0 = Monday) -> intervals
WeeklySchedule = dict[int, list[Interval]]


def _fmt(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _parse_days(selector: str) -> list[int] | None:
    """Returns weekdays, [] for a PH-only selector, None if there is no day selector."""
    days: list[int] = []
    for token in selector.split(","):
        m = _DAY_TOKEN.match(token.strip())
        if not m:
            raise HoursParseError(f"unsupported day selector: {token!r}")
        first, last = m.group(1), m.group(2)
        if first == "PH":
            continue
        a = _DAY_INDEX[first]
        b = _DAY_INDEX[last] if last else a
        span = range(a, b + 1) if a <= b else [*range(a, 7), *range(0, b + 1)]
        days.extend(d for d in span if d not in days)
    return days


def _parse_times(selector: str) -> list[Interval]:
    out = []
    for token in selector.split(","):
        m = _TIME.match(token.strip())
        if not m:
            raise HoursParseError(f"unsupported time: {token!r}")
        h1, m1, h2, m2 = map(int, m.groups())
        if h1 > 24 or h2 > 24 or m1 > 59 or m2 > 59:
            raise HoursParseError(f"bad time: {token!r}")
        start, end = h1 * 60 + m1, h2 * 60 + m2
        if end <= start:
            end += 1440  # closes after midnight
        out.append(Interval(start, end))
    return out


def parse_opening_hours(value: str) -> WeeklySchedule:
    value = value.strip()
    if not value:
        raise HoursParseError("empty")
    if value == "24/7":
        return {d: [Interval(0, 1440)] for d in range(7)}

    schedule: WeeklySchedule = {d: [] for d in range(7)}
    rules = [r.strip() for r in re.split(r";|\|\|", value) if r.strip()]
    for rule in rules:
        parts = rule.split(None, 1)
        first = parts[0]
        if _DAY_TOKEN.match(first.split(",")[0]):
            days = _parse_days(first)
            rest = parts[1].strip() if len(parts) > 1 else ""
        else:
            days = list(range(7))
            rest = rule
        if days == []:
            continue  # PH-only rule
        if rest in ("off", "closed"):
            intervals: list[Interval] = []
        elif rest == "24/7" or rest == "00:00-24:00":
            intervals = [Interval(0, 1440)]
        elif rest:
            intervals = _parse_times(rest)
        else:
            raise HoursParseError(f"rule without times: {rule!r}")
        for d in days:
            schedule[d] = list(intervals)
    return schedule


def try_parse(value: str | None) -> WeeklySchedule | None:
    if not value:
        return None
    try:
        return parse_opening_hours(value)
    except HoursParseError:
        return None


def is_open_at(schedule: WeeklySchedule, moment: datetime) -> bool:
    local = moment.astimezone(ALMATY) if moment.tzinfo else moment
    day = local.weekday()
    minute = local.hour * 60 + local.minute
    if any(i.start <= minute < i.end for i in schedule[day]):
        return True
    yesterday = (day - 1) % 7
    return any(i.end > 1440 and minute + 1440 < i.end for i in schedule[yesterday])


def is_open_now(opening_hours: str | None, now: datetime | None = None) -> bool | None:
    """None when hours are unknown or unparseable."""
    schedule = try_parse(opening_hours)
    if schedule is None:
        return None
    return is_open_at(schedule, now or datetime.now(ALMATY))


def next_change(schedule: WeeklySchedule, moment: datetime) -> datetime | None:
    """When the open/closed state flips next (within a week), for "closes at 18:00" labels."""
    local = moment.astimezone(ALMATY).replace(second=0, microsecond=0)
    state = is_open_at(schedule, local)
    midnight = local.replace(hour=0, minute=0)
    boundaries = set()
    for offset in range(-1, 8):
        day_start = midnight + timedelta(days=offset)
        for interval in schedule[day_start.weekday()]:
            boundaries.add(day_start + timedelta(minutes=interval.start))
            boundaries.add(day_start + timedelta(minutes=interval.end))
    for b in sorted(boundaries):
        if b > local and is_open_at(schedule, b) != state:
            return b
    return None
