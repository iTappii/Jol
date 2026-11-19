"""Weather proposals, "best time to visit" and the push token (phase 4)."""

from datetime import datetime

from pydantic import BaseModel, Field

from app.api.schemas import PlaceSummary
from app.models.enums import ProposalKind, ProposalStatus


class ProposalDay(BaseModel):
    day_id: int
    index: int = Field(description="0-based; day 1 of the trip is 0")
    date: str | None = None
    condition: str = Field(description="clear | cloudy | rain | heat | frost | storm")


class ProposalOut(BaseModel):
    """A change the weather suggests. The plan is not touched until it is accepted."""

    id: str
    kind: ProposalKind = Field(description="swap_days | indoor_alternative | remove_excursion")
    status: ProposalStatus
    title: str = Field(description="In the trip language")
    body: str
    created_at: datetime
    expires_at: datetime | None = None
    condition: str = Field(description="The weather behind it")
    temp_c: float | None = None
    day: ProposalDay | None = Field(None, description="The day it is about (the worse one)")
    other_day: ProposalDay | None = Field(None, description="swap_days: the day it trades with")
    score_now: float | None = Field(None, description="swap_days: Weather score of the day now")
    score_after: float | None = Field(None, description="swap_days: ...and after the swap")
    place: PlaceSummary | None = Field(
        None, description="indoor_alternative: the outdoor point it replaces; remove_excursion: "
        "the trip it takes out")
    alternatives: list[PlaceSummary] = Field(
        default_factory=list, description="indoor_alternative: up to 3 indoor places, best first")
    item_id: int | None = Field(None, description="The plan item it is about, when it is about one")


class ProposalList(BaseModel):
    items: list[ProposalOut]


class AcceptProposal(BaseModel):
    alternative_place_id: int | None = Field(
        None, description="indoor_alternative: which of the offered places; omit for the first")


class SafetyWarning(BaseModel):
    code: str = Field(description="storm | wind | cold | wet")
    text: str


class BestDayOut(BaseModel):
    date: str
    day_index: int | None = Field(None, description="Day of the trip, when the date is one")
    condition: str
    score: float = Field(description="Weather score of the place that day, 0..1")
    warnings: list[SafetyWarning] = Field(default_factory=list)


class BestHoursOut(BaseModel):
    start_minute: int = Field(description="Minutes from midnight, Asia/Almaty")
    end_minute: int
    source: str = Field(description="hourly: from the hourly forecast | estimate: from the day")


class BestTimeOut(BaseModel):
    """"Лучшее время для визита", the weather part: the best day and the best hours of it. Crowds
    join in phase 5."""

    best_day: BestDayOut | None = None
    hours: BestHoursOut | None = None
    days: list[BestDayOut] = Field(default_factory=list, description="Every day it is open")
    from_trip: bool = Field(description="True: the days are the trip's; false: the next week")
    forecast: bool = Field(description="False when no forecast is available yet")


class PushTokenIn(BaseModel):
    token: str = Field(min_length=16, max_length=255, description="APNs device token, hex")
