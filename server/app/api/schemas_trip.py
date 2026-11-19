"""Trip wire format (SSOT §3, §4, §9). Dates are ISO strings ("2026-06-02") and times are minutes
from midnight, Asia/Almaty, so the Swift side needs no date-format handling."""

from datetime import datetime

from pydantic import BaseModel, Field

from app.api.schemas import DishSummary, PlaceSummary
from app.models.enums import (
    BudgetScope,
    BudgetSegment,
    Currency,
    ItemKind,
    ItemStatus,
    Language,
    LodgingMode,
    Pace,
    StaySource,
    Style,
    Transport,
    TravelMode,
    WishKind,
    WishStatus,
)

# --- request ------------------------------------------------------------------------------------


class BudgetInput(BaseModel):
    amount: int | None = Field(None, ge=0, le=1_000_000_000,
                               description="In the request currency; omit to choose by segment")
    per: BudgetScope = BudgetScope.trip
    includes_lodging: bool = Field(True, description="Does the amount cover the hotel?")
    segment: BudgetSegment | None = Field(
        None, description="Chosen directly, or derived from the amount when omitted")


class StayInput(BaseModel):
    """Lodging: an address (geocoded here) or coordinates, and the price of a night."""

    address: str | None = Field(None, max_length=255)
    lat: float | None = Field(None, ge=-90, le=90)
    lon: float | None = Field(None, ge=-180, le=180)
    price_per_night: int = Field(ge=0, le=100_000_000, description="In the request currency")
    first_night: int = Field(0, ge=0, le=29, description="0 = the first night of the trip")
    last_night: int | None = Field(None, ge=0, le=29, description="Omit = until the end")


class TripRequest(BaseModel):
    currency: Currency = Currency.KZT
    start_date: str | None = Field(None, description="YYYY-MM-DD; omit when dates are unknown")
    days: int = Field(ge=1, le=30)
    budget: BudgetInput = BudgetInput()
    lodging_mode: LodgingMode = LodgingMode.ignore
    stays: list[StayInput] = Field(default_factory=list, max_length=8)
    place_ids: list[int] = Field(default_factory=list, max_length=30)
    dish_ids: list[int] = Field(default_factory=list, max_length=20)
    styles: list[Style] = Field(default_factory=list, max_length=6)
    pace: Pace = Pace.calm
    transport: Transport = Transport.walk_transit
    quiet: bool = False
    top_route: bool = Field(
        False, description="Steps 3-6 skipped: the 'Top Almaty' route from days and budget only")
    language: Language = Language.en


# --- response -----------------------------------------------------------------------------------


class WeatherOut(BaseModel):
    source: str = Field(description="forecast | climate")
    condition: str = Field(description="clear | cloudy | rain | heat | frost | storm")
    t_max: float | None = None
    t_min: float | None = None
    precip_prob: float | None = None
    wind_ms: float | None = None


class LegOut(BaseModel):
    mode: TravelMode
    minutes: int
    distance_m: int
    cost_kzt: int


class AlternativeOut(BaseModel):
    segment: BudgetSegment
    place_id: int
    name: str
    cost_kzt: int


class PlanItemOut(BaseModel):
    id: int
    position: int
    kind: ItemKind
    meal: str | None = Field(None, description="lunch | dinner")
    start_minute: int
    duration_min: int
    is_mandatory: bool
    cost_kzt: int
    status: ItemStatus
    reason: str = Field(description="Why this place today, in the trip language")
    reason_code: str
    place: PlaceSummary
    leg_to_next: LegOut | None = Field(
        None, description="Path to the next point; for the last one, back to the stay")
    alternatives: list[AlternativeOut]


class DayPlanOut(BaseModel):
    id: int
    index: int
    date: str | None = None
    version: int
    segment: BudgetSegment
    theme: str
    theme_label: str
    is_excursion: bool
    overnight: bool
    weather: WeatherOut
    base_lat: float
    base_lon: float
    stay_id: int | None = None
    entry_kzt: int
    food_kzt: int
    transport_kzt: int
    lodging_kzt: int
    spend_kzt: int = Field(description="Entries + food + transport, comparable with the budget")
    total_kzt: int = Field(description="spend + lodging")
    depart_leg: LegOut | None = Field(None, description="From the stay to the first point")
    items: list[PlanItemOut]


class WishOut(BaseModel):
    id: int
    kind: WishKind
    status: WishStatus
    unplaced_reason: str | None = None
    reason_text: str | None = Field(None, description="Why it did not fit, in the trip language")
    place: PlaceSummary | None = None
    dish: DishSummary | None = None


class StayOut(BaseModel):
    id: int
    address: str | None = None
    lat: float | None = None
    lon: float | None = None
    first_night: int
    last_night: int | None = None
    price_per_night_kzt: int
    source: StaySource


class BudgetSummary(BaseModel):
    segment: BudgetSegment
    currency: Currency
    budget_total_kzt: int | None = None
    daily_budget_kzt: int | None = None
    planned_spend_kzt: int
    planned_lodging_kzt: int
    planned_total_kzt: int
    over_budget_pct: int | None = Field(
        None, description="How far planned spend is above the budget, % (omitted when within)")


class TripWarning(BaseModel):
    code: str
    message: str
    day: int | None = None


class TripDetail(BaseModel):
    id: str
    created_at: datetime
    saved: bool = Field(description="True once the trip belongs to an account")
    start_date: str | None = None
    days_count: int
    language: Language
    currency: Currency
    pace: Pace
    transport: Transport
    quiet: bool
    is_top_route: bool
    styles: list[Style]
    lodging_mode: LodgingMode
    stays: list[StayOut]
    wishes: list[WishOut]
    days: list[DayPlanOut]
    budget: BudgetSummary
    warnings: list[TripWarning]
    claim_token: str | None = Field(
        None, description="Only in the generate response of an anonymous trip: keep it in the "
        "Keychain, send it as `Authorization: Trip <token>` to read the trip and to claim it "
        "after sign-in")


class TripListItem(BaseModel):
    id: str
    created_at: datetime
    start_date: str | None = None
    days_count: int
    segment: BudgetSegment
    items_count: int


class TripList(BaseModel):
    items: list[TripListItem]
