from datetime import datetime

from app.api.schemas import DayHours, DishSummary, HoursInterval, PlaceDetail, PlaceSummary
from app.core.config import get_settings
from app.domain.hours import ALMATY, is_open_at, next_change, try_parse
from app.models import Dish, Place
from app.models.enums import Language


def public_url(value: str | None) -> str | None:
    """Photos are stored as absolute URLs or as keys in our S3 bucket."""
    if not value:
        return None
    if value.startswith(("http://", "https://")):
        return value
    s = get_settings()
    return f"{s.s3_public_url.rstrip('/')}/{s.s3_bucket}/{value.lstrip('/')}"


def dish_summary(dish: Dish, lang: Language) -> DishSummary:
    return DishSummary(
        id=dish.id,
        slug=dish.slug,
        name=dish.name(lang),
        description=dish.description(lang),
        photo_url=public_url(dish.photo_url),
    )


def _open_now(place: Place, now: datetime) -> bool | None:
    schedule = try_parse(place.opening_hours)
    return None if schedule is None else is_open_at(schedule, now)


def place_summary(
    place: Place, lang: Language, now: datetime, distance_m: float | None = None
) -> PlaceSummary:
    return PlaceSummary(
        id=place.id,
        slug=place.slug,
        name=place.name(lang),
        category=place.category,
        weather_type=place.weather_type,
        segment=place.segment,
        lat=place.lat,
        lon=place.lon,
        avg_check_kzt=place.avg_check_kzt,
        entry_price_kzt=place.entry_price_kzt,
        is_open_now=_open_now(place, now),
        is_day_trip=place.is_day_trip,
        rating=place.rating,
        photo_url=public_url(place.photo_urls[0] if place.photo_urls else None),
        distance_m=round(distance_m, 1) if distance_m is not None else None,
    )


def place_detail(place: Place, lang: Language, now: datetime) -> PlaceDetail:
    schedule = try_parse(place.opening_hours)
    weekly: list[DayHours] = []
    until = None
    if schedule is not None:
        for day in range(7):
            intervals = []
            for i in schedule[day]:
                opens, closes = i.label()
                intervals.append(HoursInterval(opens=opens, closes=closes))
            weekly.append(DayHours(weekday=day + 1, intervals=intervals))
        until = next_change(schedule, now)

    summary = place_summary(place, lang, now)
    return PlaceDetail(
        **summary.model_dump(),
        description=place.description(lang),
        tags=list(place.tags or []),
        opening_hours=place.opening_hours,
        weekly_hours=weekly,
        open_status_until=until,
        visit_duration_min=place.visit_duration_min,
        altitude_m=place.altitude_m,
        remoteness=place.remoteness,
        photo_urls=[u for u in (public_url(p) for p in place.photo_urls or []) if u],
        dishes=[dish_summary(d, lang) for d in place.dishes],
        address=place.address,
        website=place.website,
        phone=place.phone,
    )


def now_almaty() -> datetime:
    return datetime.now(ALMATY)
