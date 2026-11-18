"""Budget arithmetic (SSOT §3, §4, §4.1).

The tourist enters a sum for the trip or per day, with or without lodging, and the price of a
night themselves. From that we get the daily spending money and the budget segment.
"""

from dataclasses import dataclass

from app.domain.segments import DAILY_SPEND_KZT, segment_for
from app.domain.trip.types import SEGMENTS, StayInfo


@dataclass(frozen=True)
class ResolvedBudget:
    segment: str
    daily_spend_kzt: int | None  # money for entries, food, transport per day; None = unknown
    lodging_total_kzt: int
    total_kzt: int | None  # what the tourist said they will spend overall
    lodging_exceeds_budget: bool = False


def nights_of(days: int) -> int:
    """The arrival day has a night, the departure day does not."""
    return max(days - 1, 0)


def lodging_total(stays: list[StayInfo], days: int) -> int:
    n = nights_of(days)
    total = 0
    for night in range(n):
        stay = stay_for_night(stays, night)
        total += stay.price_per_night_kzt if stay else 0
    return total


def stay_for_night(stays: list[StayInfo], night: int) -> StayInfo | None:
    for s in stays:
        last = s.last_night if s.last_night is not None else 10_000
        if s.first_night <= night <= last:
            return s
    return None


def resolve_budget(
    *,
    days: int,
    amount_kzt: int | None,
    per: str,  # trip | day
    includes_lodging: bool,
    stays: list[StayInfo],
    explicit_segment: str | None,
) -> ResolvedBudget:
    lodging = lodging_total(stays, days)
    if amount_kzt is None:
        segment = explicit_segment or "mid"
        return ResolvedBudget(segment, None, lodging, None)

    total = amount_kzt * days if per == "day" else amount_kzt
    spend_total = total - lodging if includes_lodging else total
    exceeds = spend_total <= 0
    daily = max(spend_total, 0) // max(days, 1)
    segment = explicit_segment or segment_for(daily, DAILY_SPEND_KZT).value
    assert segment in SEGMENTS
    return ResolvedBudget(
        segment, daily, lodging, total + (0 if includes_lodging else lodging), exceeds
    )
