"""Score of a place for a day (SSOT §4):

    Score = w_i*Interest + w_w*Weather + w_b*Budget + w_r*Rating + w_c*Crowd (+ Boost, phase 8)

Every component is 0..1; the weights come from data/route_config.yaml.
"""

from app.domain.trip.config import RouteConfig
from app.domain.trip.types import SEGMENTS, DayWeather, PlaceInfo, TripInput
from app.domain.trip.weather import weather_score


def place_style_tags(cfg: RouteConfig, place: PlaceInfo) -> set[str]:
    """Tags of the place plus the ones its category implies (a restaurant is `food`)."""
    tags = set(place.tags)
    if place.is_food:
        tags.add("food")
    if place.category in ("bar",):
        tags.add("nightlife")
    return tags


def matched_styles(cfg: RouteConfig, place: PlaceInfo, styles: frozenset[str]) -> list[str]:
    tags = place_style_tags(cfg, place)
    return sorted(s for s in styles if tags & set(cfg.style_tags.get(s, [])))


def interest(cfg: RouteConfig, place: PlaceInfo, styles: frozenset[str]) -> float:
    sc = cfg.scoring
    if not styles:
        return min(1.0, sc.interest_neutral + (sc.interest_top_bonus if "top" in place.tags else 0))
    hits = len(matched_styles(cfg, place, styles))
    needed = min(len(styles), 2)  # matching two styles is as good as it gets
    return sc.interest_floor + (1 - sc.interest_floor) * min(1.0, hits / needed)


def budget_fit(cfg: RouteConfig, place: PlaceInfo, segment: str) -> float:
    b = cfg.scoring.budget
    if place.segment is None:
        return b.unknown
    gap = abs(SEGMENTS.index(place.segment) - SEGMENTS.index(segment))
    return b.same if gap == 0 else b.adjacent if gap == 1 else b.far


def rating_fit(cfg: RouteConfig, place: PlaceInfo) -> float:
    return (place.rating if place.rating is not None else cfg.scoring.rating_default) / 5


def score(
    cfg: RouteConfig,
    place: PlaceInfo,
    trip: TripInput,
    weather: DayWeather,
    segment: str | None = None,
) -> float:
    sc = cfg.scoring
    w = sc.weights
    if trip.quiet and sc.crowd_data_available:
        w = sc.quiet_weights
    return (
        w.interest * interest(cfg, place, trip.styles)
        + w.weather * weather_score(cfg, weather.condition, place.weather_type)
        + w.budget * budget_fit(cfg, place, segment or trip.segment)
        + w.rating * rating_fit(cfg, place)
        + w.crowd * sc.crowd_constant
    )
