from types import SimpleNamespace

from app.domain.segments import FOOD_CHECK_KZT, segment_for, segment_mismatch
from app.models.enums import BudgetSegment, PlaceCategory


def test_segment_for_boundaries():
    assert segment_for(3_999, FOOD_CHECK_KZT) == BudgetSegment.economy
    assert segment_for(4_000, FOOD_CHECK_KZT) == BudgetSegment.mid
    assert segment_for(12_000, FOOD_CHECK_KZT) == BudgetSegment.premium


def test_mismatch_only_for_food():
    cafe = SimpleNamespace(category=PlaceCategory.cafe, segment=BudgetSegment.economy,
                           avg_check_kzt=5_500)
    assert segment_mismatch(cafe).startswith("mid")
    museum = SimpleNamespace(category=PlaceCategory.museum, segment=BudgetSegment.economy,
                             avg_check_kzt=5_500)
    assert segment_mismatch(museum) is None
