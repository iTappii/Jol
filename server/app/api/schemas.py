"""Wire format of the public API. Names here become Swift types (Components.Schemas.*)."""

from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import BudgetSegment, Currency, PlaceCategory, WeatherType


class Problem(BaseModel):
    detail: str


class HoursInterval(BaseModel):
    opens: str = Field(examples=["09:00"])
    closes: str = Field(examples=["18:00"], description="May be earlier than opens: past midnight")


class DayHours(BaseModel):
    weekday: int = Field(ge=1, le=7, description="1 = Monday … 7 = Sunday")
    intervals: list[HoursInterval] = Field(description="Empty = closed that day")


class DishSummary(BaseModel):
    id: int
    slug: str
    name: str
    description: str | None = None
    photo_url: str | None = None


class PlaceSummary(BaseModel):
    """Enough to draw a pin and a list row."""

    id: int
    slug: str
    name: str
    category: PlaceCategory
    weather_type: WeatherType
    segment: BudgetSegment | None = None
    lat: float
    lon: float
    avg_check_kzt: int | None = None
    entry_price_kzt: int | None = None
    is_open_now: bool | None = Field(None, description="None = hours unknown")
    is_day_trip: bool
    rating: float | None = None
    photo_url: str | None = None
    distance_m: float | None = Field(None, description="Only in /places/nearby")


class PlaceDetail(PlaceSummary):
    """Place card (SSOT §10). Crowd, best time and points blocks arrive in later phases."""

    description: str | None = None
    tags: list[str]
    opening_hours: str | None = Field(None, description="Raw OSM opening_hours")
    weekly_hours: list[DayHours] = Field(description="Empty when hours are unknown")
    open_status_until: datetime | None = Field(
        None, description="When is_open_now flips next (Asia/Almaty)"
    )
    visit_duration_min: int | None = None
    altitude_m: int | None = None
    remoteness: float | None = None
    photo_urls: list[str]
    dishes: list[DishSummary]
    address: str | None = None
    website: str | None = None
    phone: str | None = None


class PlaceList(BaseModel):
    items: list[PlaceSummary]
    total: int


class DishDetail(DishSummary):
    places: list[PlaceSummary]


class DishList(BaseModel):
    items: list[DishSummary]


class OfflineRegion(BaseModel):
    id: str
    min_lat: float
    min_lon: float
    max_lat: float
    max_lon: float
    min_zoom: int
    max_zoom: int


class CurrencyRate(BaseModel):
    currency: Currency
    kzt_per_unit: float


class AppConfig(BaseModel):
    style_url: str = Field(description="MapLibre style; append ?lang=en|ru")
    map_center_lat: float
    map_center_lon: float
    map_zoom: float
    offline_regions: list[OfflineRegion]
    currency_rates: list[CurrencyRate]
