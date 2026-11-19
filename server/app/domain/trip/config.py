"""Typed view of data/route_config.yaml. Unknown keys are errors, so a typo cannot silently
leave a weight at its default."""

from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, model_validator

DEFAULT_PATH = Path(__file__).resolve().parents[3] / "data" / "route_config.yaml"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Weights(_Strict):
    interest: float
    weather: float
    budget: float
    rating: float
    crowd: float

    @model_validator(mode="after")
    def _sum_to_one(self) -> "Weights":
        total = self.interest + self.weather + self.budget + self.rating + self.crowd
        if abs(total - 1.0) > 1e-9:
            raise ValueError(f"weights must sum to 1, got {total}")
        return self


class BudgetScores(_Strict):
    same: float
    adjacent: float
    far: float
    unknown: float


class Scoring(_Strict):
    weights: Weights
    quiet_weights: Weights
    crowd_data_available: bool
    crowd_constant: float
    interest_floor: float
    interest_neutral: float
    interest_top_bonus: float
    rating_default: float
    budget: BudgetScores


class WeatherClassify(_Strict):
    clear_precip_below: float
    rain_precip_above: float
    wind_clear_below_ms: float
    heat_above_c: float
    frost_below_c: float
    storm_codes: list[int]
    storm_gust_ms: float
    rain_codes: list[int]
    forecast_days: int


class ClimateNorm(_Strict):
    t_max: float
    t_min: float
    precip_prob: float
    wind_ms: float


class Pace(_Strict):
    min_sights: int
    max_sights: int


class ExcursionDay(_Strict):
    start_minute: int
    end_minute: int
    fill_max_sights: int
    fill_radius_km: float
    next_day_start_minute: int


class DayConfig(_Strict):
    start_minute: int
    end_minute: int
    lunch_start: tuple[int, int]
    dinner_start: tuple[int, int]
    default_visit_min: int
    default_meal_min: int
    default_excursion_visit_min: int
    pace: dict[str, Pace]
    hard_cap_sights: int
    max_meals: int
    drop_penalty_sight: int
    drop_penalty_meal: int
    fill_min_score: float
    fill_min_weather: float
    fill_radius_km: float
    food_radius_km: float
    food_fallback_radius_km: float
    center: tuple[float, float]
    proximity_bonus: float
    food_proximity_bonus: float
    excursion: ExcursionDay


class ModeRule(_Strict):
    walk_max_km: float
    transit_max_km: float | None = None
    then: str


class TravelCosts(_Strict):
    transit_fare_kzt: int
    taxi_base_kzt: int
    taxi_per_km_kzt: int
    car_per_km_kzt: int


class Travel(_Strict):
    detour_factor: float
    transfer_min_km: float
    speeds_kmh: dict[str, float]
    overhead_min: dict[str, float]
    mode_rules: dict[str, ModeRule]
    costs: TravelCosts
    excursion_transport_kzt: dict[str, int]
    guesthouse_night_kzt: dict[str, int]


class Food(_Strict):
    default_check_kzt: dict[str, int]


class BudgetRules(_Strict):
    overspend_warn_pct: float


class Alternatives(_Strict):
    radius_km: float
    food_radius_km: float


class Editing(_Strict):
    replacement_count: int
    replacement_pool: int
    replacement_radius_km: float


class Directions(_Strict):
    stop_walk_m: int
    transit_wait_min: int
    transit_max_km: float
    path_max_points: int


class Cells(_Strict):
    grid_deg: float
    altitude_band_m: int
    default_altitude_m: int


class Adapt(_Strict):
    swap_drop: float
    swap_min_gain: float
    storm_lookahead_days: int
    rain_now_minutes: int
    rain_candidates: int
    banner_ttl_min: int
    proposal_ttl_hours: int
    mountain_altitude_m: int
    safety_wind_ms: float
    safety_cold_c: float
    best_time_days: int
    day_hours: tuple[int, int]
    heat_morning: tuple[int, int]
    heat_evening: tuple[int, int]


class RouteConfig(_Strict):
    scoring: Scoring
    style_tags: dict[str, list[str]]
    weather_scores: dict[str, dict[str, float]]
    weather_classify: WeatherClassify
    climate: dict[int, ClimateNorm]
    day: DayConfig
    travel: Travel
    food: Food
    budget: BudgetRules
    alternatives: Alternatives
    editing: Editing
    directions: Directions
    cells: Cells
    place_weather_overrides: dict[str, dict[str, float]]
    adapt: Adapt

    @model_validator(mode="after")
    def _complete(self) -> "RouteConfig":
        if set(self.climate) != set(range(1, 13)):
            raise ValueError("climate needs all 12 months")
        conditions = set(self.weather_scores)
        for tag, table in self.place_weather_overrides.items():
            if set(table) != conditions:
                raise ValueError(f"place_weather_overrides[{tag}] needs {sorted(conditions)}")
        for segment in ("economy", "mid", "premium"):
            for name, table in (
                ("mode_rules", self.travel.mode_rules),
                ("excursion_transport_kzt", self.travel.excursion_transport_kzt),
                ("guesthouse_night_kzt", self.travel.guesthouse_night_kzt),
                ("default_check_kzt", self.food.default_check_kzt),
            ):
                if segment not in table:
                    raise ValueError(f"{name} lacks segment {segment}")
        return self


def load_route_config(path: Path | str = DEFAULT_PATH) -> RouteConfig:
    return RouteConfig.model_validate(yaml.safe_load(Path(path).read_text()))


@lru_cache
def get_route_config() -> RouteConfig:
    return load_route_config()
