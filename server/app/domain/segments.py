"""Budget segment thresholds (SSOT §4) — starting hypotheses, to be checked on real prices.

`places-report` flags places whose editor-set segment disagrees with their average check, so the
thresholds in the SSOT can be corrected before launch (phase 1 task).
"""

from app.models.enums import FOOD_CATEGORIES, BudgetSegment

#: Average food check per person, KZT: (min inclusive, max exclusive).
FOOD_CHECK_KZT: dict[BudgetSegment, tuple[int, int | None]] = {
    BudgetSegment.economy: (0, 4_000),
    BudgetSegment.mid: (4_000, 12_000),
    BudgetSegment.premium: (12_000, None),
}

#: Daily spend without lodging, KZT (used by route generation in phase 2).
DAILY_SPEND_KZT: dict[BudgetSegment, tuple[int, int | None]] = {
    BudgetSegment.economy: (0, 20_000),
    BudgetSegment.mid: (20_000, 60_000),
    BudgetSegment.premium: (60_000, None),
}

#: Lodging per night, KZT.
LODGING_KZT: dict[BudgetSegment, tuple[int, int | None]] = {
    BudgetSegment.economy: (0, 15_000),
    BudgetSegment.mid: (15_000, 45_000),
    BudgetSegment.premium: (45_000, None),
}


def segment_for(amount: int, table: dict[BudgetSegment, tuple[int, int | None]]) -> BudgetSegment:
    for segment, (low, high) in table.items():
        if amount >= low and (high is None or amount < high):
            return segment
    return BudgetSegment.premium


def segment_mismatch(place) -> str | None:  # noqa: ANN001 - Place, avoids an import cycle
    """For food places: 'mid by check 5 500 ₸, set economy', else None."""
    if place.category not in FOOD_CATEGORIES or place.segment is None or not place.avg_check_kzt:
        return None
    expected = segment_for(place.avg_check_kzt, FOOD_CHECK_KZT)
    if expected == place.segment:
        return None
    return f"{expected.value} by check {place.avg_check_kzt:,} ₸, set {place.segment.value}"
