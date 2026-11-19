import pytest
import yaml
from pydantic import ValidationError

from app.domain.trip import types
from app.domain.trip.config import DEFAULT_PATH, RouteConfig, load_route_config
from app.models.enums import FOOD_CATEGORIES, BudgetSegment


def test_config_loads_and_weights_sum_to_one():
    cfg = load_route_config()
    w = cfg.scoring.weights
    assert abs(w.interest + w.weather + w.budget + w.rating + w.crowd - 1) < 1e-9
    assert cfg.scoring.quiet_weights.crowd == 0.30  # SSOT §4: Crowd grows to 0.30 in "Тишина"
    assert cfg.day.pace["calm"].max_sights == 4 and cfg.day.pace["active"].max_sights == 6


def test_typo_in_config_is_an_error():
    raw = yaml.safe_load(DEFAULT_PATH.read_text())
    raw["scoring"]["wieghts"] = raw["scoring"].pop("weights")
    with pytest.raises(ValidationError):
        RouteConfig.model_validate(raw)


def test_weights_must_sum_to_one():
    raw = yaml.safe_load(DEFAULT_PATH.read_text())
    raw["scoring"]["weights"]["interest"] = 0.5
    with pytest.raises(ValidationError):
        RouteConfig.model_validate(raw)


def test_domain_constants_match_the_orm_enums():
    assert types.SEGMENTS == tuple(s.value for s in BudgetSegment)
    assert types.FOOD_CATEGORIES == frozenset(c.value for c in FOOD_CATEGORIES)
