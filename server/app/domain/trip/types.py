"""Plain data passed in and out of the generator. Ids refer to database rows, but nothing here
touches the database."""

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum

from app.domain.hours import WeeklySchedule

#: Mirrors app.models.enums (a test keeps them in sync); kept as strings so this package has no
#: dependency on the ORM.
SEGMENTS = ("economy", "mid", "premium")
FOOD_CATEGORIES = frozenset({"restaurant", "cafe", "bar"})


class Condition(StrEnum):
    clear = "clear"
    cloudy = "cloudy"
    rain = "rain"
    heat = "heat"
    frost = "frost"
    storm = "storm"


class Mode(StrEnum):
    walk = "walk"
    transit = "transit"
    taxi = "taxi"
    car = "car"
    transfer = "transfer"  # tour / shared transfer to an excursion


@dataclass(frozen=True)
class Point:
    lat: float
    lon: float


@dataclass(frozen=True)
class PlaceInfo:
    id: int
    name_en: str
    name_ru: str
    point: Point
    category: str
    weather_type: str
    segment: str | None
    tags: frozenset[str]
    avg_check_kzt: int | None
    entry_price_kzt: int | None
    hours: WeeklySchedule | None  # None = unknown: treated as always open
    visit_min: int | None
    rating: float | None
    is_day_trip: bool
    dish_ids: frozenset[int] = frozenset()
    altitude_m: int | None = None

    @property
    def is_food(self) -> bool:
        return self.category in FOOD_CATEGORIES


@dataclass(frozen=True)
class DayWeather:
    source: str  # forecast | climate
    condition: Condition
    t_max: float | None = None
    t_min: float | None = None
    precip_prob: float | None = None
    wind_ms: float | None = None
    code: int | None = None


@dataclass(frozen=True)
class HourWeather:
    """One hour of the hourly forecast (or the current weather). `at` is local Almaty time."""

    at: datetime
    condition: Condition
    temp: float | None = None
    precip_prob: float | None = None
    wind_ms: float | None = None


@dataclass(frozen=True)
class StayInfo:
    """Where the tourist sleeps. `first_night` .. `last_night` are 0-based night indexes."""

    point: Point
    price_per_night_kzt: int
    first_night: int = 0
    last_night: int | None = None  # None = until the end of the trip
    ref: int | None = None  # caller's key, returned on DayPlan.stay_ref


@dataclass
class TripInput:
    days: int
    start_date: date | None
    segment: str
    styles: frozenset[str] = frozenset()
    pace: str = "calm"
    transport: str = "walk_transit"  # walk_transit | taxi | own_car
    quiet: bool = False
    wish_place_ids: list[int] = field(default_factory=list)
    wish_dish_ids: list[int] = field(default_factory=list)
    stays: list[StayInfo] = field(default_factory=list)
    daily_budget_kzt: int | None = None  # spending without lodging, per day


# --- result -------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Leg:
    mode: Mode
    minutes: int
    distance_m: int
    cost_kzt: int


@dataclass(frozen=True)
class Reason:
    """Why a place is in the plan. Rendered into text by explain.py (templates now, LLM later)."""

    code: str
    params: dict[str, str | int] = field(default_factory=dict)


@dataclass(frozen=True)
class Alternative:
    segment: str
    place_id: int
    cost_kzt: int


@dataclass
class PlannedItem:
    place_id: int
    kind: str  # sight | meal
    meal: str | None  # lunch | dinner
    start_min: int
    duration_min: int
    mandatory: bool
    cost_kzt: int
    reason: Reason
    leg_to_next: Leg | None = None  # the last item's leg goes back to the stay
    alternatives: list[Alternative] = field(default_factory=list)


@dataclass
class PlannedDay:
    index: int
    date: date | None
    weather: DayWeather
    base: Point
    stay_ref: int | None
    segment: str
    theme: str
    is_excursion: bool
    overnight: bool
    items: list[PlannedItem] = field(default_factory=list)
    #: Weather of the other cells that day (mountains, other towns); see `weather.place_cell`.
    cell_weather: dict[str, DayWeather] = field(default_factory=dict)
    depart_leg: Leg | None = None
    entry_kzt: int = 0
    food_kzt: int = 0
    transport_kzt: int = 0
    lodging_kzt: int = 0

    @property
    def spend_kzt(self) -> int:
        """Spending without lodging, comparable with the daily budget."""
        return self.entry_kzt + self.food_kzt + self.transport_kzt


@dataclass(frozen=True)
class Unplaced:
    kind: str  # place | dish
    ref_id: int
    reason: str  # trip_too_short | no_excursion_day | closed | no_capacity | no_time |
    #              no_place_for_dish | no_meal_slot


@dataclass(frozen=True)
class Warning:
    code: str
    params: dict[str, str | int | float] = field(default_factory=dict)


@dataclass
class PlanResult:
    days: list[PlannedDay]
    unplaced: list[Unplaced]
    warnings: list[Warning]
    # place_id -> wish kind for items that fulfil a wish (so the API can mark wishes "planned")
    fulfilled_places: set[int] = field(default_factory=set)
    fulfilled_dishes: set[int] = field(default_factory=set)
