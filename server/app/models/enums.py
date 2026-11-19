"""Enumerations shared by models and API schemas (SSOT §2, §9).

Stored as VARCHAR + CHECK (non-native enums) so adding a value is a one-line migration.
"""

from enum import StrEnum


class Role(StrEnum):
    tourist = "tourist"
    moderator = "moderator"
    sponsor = "sponsor"
    admin = "admin"


class Language(StrEnum):
    en = "en"
    ru = "ru"


class Currency(StrEnum):
    KZT = "KZT"
    USD = "USD"
    EUR = "EUR"
    RUB = "RUB"


class Navigator(StrEnum):
    apple = "apple"
    dgis = "dgis"
    google = "google"


class WeatherType(StrEnum):
    """SSOT §2: where the visit happens, drives the Weather score (§5)."""

    indoor = "indoor"
    outdoor = "outdoor"
    mixed = "mixed"


class BudgetSegment(StrEnum):
    """SSOT §4 budget segments: Эконом / Средний / Премиум."""

    economy = "economy"
    mid = "mid"
    premium = "premium"


class PlaceCategory(StrEnum):
    attraction = "attraction"
    museum = "museum"
    theatre = "theatre"
    park = "park"
    nature = "nature"
    viewpoint = "viewpoint"
    ski_resort = "ski_resort"
    cable_car = "cable_car"
    activity = "activity"
    monument = "monument"
    religious = "religious"
    market = "market"
    mall = "mall"
    restaurant = "restaurant"
    cafe = "cafe"
    bar = "bar"
    other = "other"


#: Default weather type for a category; editors can override per place.
CATEGORY_WEATHER: dict[PlaceCategory, WeatherType] = {
    PlaceCategory.attraction: WeatherType.mixed,
    PlaceCategory.museum: WeatherType.indoor,
    PlaceCategory.theatre: WeatherType.indoor,
    PlaceCategory.park: WeatherType.outdoor,
    PlaceCategory.nature: WeatherType.outdoor,
    PlaceCategory.viewpoint: WeatherType.outdoor,
    PlaceCategory.ski_resort: WeatherType.outdoor,
    PlaceCategory.cable_car: WeatherType.outdoor,
    PlaceCategory.activity: WeatherType.mixed,
    PlaceCategory.monument: WeatherType.outdoor,
    PlaceCategory.religious: WeatherType.mixed,
    PlaceCategory.market: WeatherType.mixed,
    PlaceCategory.mall: WeatherType.indoor,
    PlaceCategory.restaurant: WeatherType.indoor,
    PlaceCategory.cafe: WeatherType.indoor,
    PlaceCategory.bar: WeatherType.indoor,
    PlaceCategory.other: WeatherType.mixed,
}

#: Categories that count as "food near the points" in route generation (phase 2).
FOOD_CATEGORIES = {PlaceCategory.restaurant, PlaceCategory.cafe, PlaceCategory.bar}


# --- phase 2: trips and sign-in ------------------------------------------------------------------


class Pace(StrEnum):
    calm = "calm"  # 3-4 sights a day
    active = "active"  # 5-6 sights a day


class Transport(StrEnum):
    walk_transit = "walk_transit"
    taxi = "taxi"
    own_car = "own_car"


class Style(StrEnum):
    """Onboarding step 6 chips (SSOT §3)."""

    nature = "nature"
    city = "city"
    food = "food"
    history = "history"
    nightlife = "nightlife"
    quiet = "quiet"  # "подальше от людей"


class LodgingMode(StrEnum):
    booked = "booked"  # Уже забронировал
    suggest = "suggest"  # Подберите мне (phase 6; until then: from the centre)
    ignore = "ignore"  # Не учитывать


class BudgetScope(StrEnum):
    trip = "trip"
    day = "day"


class WishKind(StrEnum):
    place = "place"
    dish = "dish"


class WishStatus(StrEnum):
    planned = "planned"  # в плане
    unplaced = "unplaced"  # не влезло


class StaySource(StrEnum):
    own = "own"
    suggested = "suggested"


class ItemKind(StrEnum):
    sight = "sight"
    meal = "meal"


class ItemStatus(StrEnum):
    planned = "planned"
    visited = "visited"
    skipped = "skipped"


class TravelMode(StrEnum):
    walk = "walk"
    transit = "transit"
    taxi = "taxi"
    car = "car"
    transfer = "transfer"


class AuthProvider(StrEnum):
    apple = "apple"
    google = "google"
    email = "email"


# --- phase 4: weather and adapting the plan ------------------------------------------------------


class SnapshotKind(StrEnum):
    current = "current"
    hourly = "hourly"
    daily = "daily"


class ProposalKind(StrEnum):
    swap_days = "swap_days"  # "В воскресенье дождь — поменять дни"
    indoor_alternative = "indoor_alternative"  # rain now, next point is outdoor
    remove_excursion = "remove_excursion"  # storm on a mountain trip: take it out of the plan


class ProposalStatus(StrEnum):
    proposed = "proposed"
    accepted = "accepted"
    declined = "declined"
    expired = "expired"  # nobody answered in time, or the plan changed under it
