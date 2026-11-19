"""Weather proposals (accept / decline), "best time to visit" and the push token (phase 4).

Proposals belong to a trip and are reached the way the trip is: its owner, or the holder of the
claim token of a trip nobody saved yet."""

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api.deps import current_user, optional_user
from app.api.schemas import Problem
from app.api.schemas_trip import EditProblem, TripDetail
from app.api.schemas_weather import (
    AcceptProposal,
    BestDayOut,
    BestHoursOut,
    BestTimeOut,
    ProposalDay,
    ProposalList,
    ProposalOut,
    PushTokenIn,
    SafetyWarning,
)
from app.api.serializers import now_almaty, place_summary
from app.api.trip_serializers import trip_detail
from app.api.trips import (
    NOT_FOUND,
    _get_trip,
    _problem,
    _trip_token,
    get_edit_deps,
)
from app.core.config import Settings, get_settings
from app.core.db import get_session
from app.domain.trip.adapt import best_time
from app.domain.trip.config import RouteConfig, get_route_config
from app.domain.trip.types import DayWeather
from app.domain.trip.weather import city_cell, day_weather_from_dict, place_cell
from app.domain.trip.weather_text import safety_text
from app.models import DayPlan, Place, PlanProposal, Trip, User
from app.models.enums import Language
from app.services import adapt
from app.services import weather_store as store
from app.services.plan_edit import EditDeps, EditRejected, day_weather
from app.services.trips import almaty_today, load_trip, to_place_info

router = APIRouter(tags=["weather"])


# --- proposals -----------------------------------------------------------------------------------


def _day_ref(day: DayPlan | None) -> ProposalDay | None:
    if day is None:
        return None
    return ProposalDay(day_id=day.id, index=day.day_index,
                       date=day.date.isoformat() if day.date else None,
                       condition=day_weather(day).condition.value)


def proposal_out(db: Session, trip: Trip, p: PlanProposal, today: date) -> ProposalOut:
    rows = {d.id: d for d in trip.day_plans}
    pl = p.payload
    ids = [i for i in [pl.get("place_id"), *(pl.get("alternatives") or [])] if i is not None]
    places = {x.id: x for x in db.scalars(select(Place).where(Place.id.in_(ids)))} if ids else {}
    lang, now = trip.language, now_almaty()
    title, body = adapt.proposal_texts(db, trip, p, today)
    return ProposalOut(
        id=str(p.id), kind=p.kind, status=p.status, title=title, body=body,
        created_at=p.created_at, expires_at=p.expires_at, condition=pl.get("condition", "rain"),
        temp_c=pl.get("temp"), day=_day_ref(rows.get(pl.get("day_id"))),
        other_day=_day_ref(rows.get(pl.get("other_id"))), score_now=pl.get("score_now"),
        score_after=pl.get("score_after"),
        place=place_summary(places[pl["place_id"]], lang, now) if pl.get("place_id") in places
        else None,
        alternatives=[place_summary(places[i], lang, now) for i in pl.get("alternatives") or []
                      if i in places],
        item_id=pl.get("item_id"),
    )


@router.get("/trips/{trip_id}/proposals", name="listProposals", response_model=ProposalList,
            responses=NOT_FOUND)
def list_proposals(
    trip_id: str,
    request: Request,
    db: Session = Depends(get_session),
    user: User | None = Depends(optional_user),
) -> ProposalList:
    """What the weather suggests for this trip right now: swap days, an indoor place instead of
    an outdoor one, take a mountain trip out of a storm. Only open suggestions are listed."""
    trip = _get_trip(db, trip_id, user, _trip_token(request))
    adapt.expire_stale(db, trip, now_almaty())
    db.commit()
    today = almaty_today()
    return ProposalList(items=[
        proposal_out(db, trip, p, today) for p in adapt.open_proposals(db, trip.id)
    ])


def _proposal(db: Session, trip: Trip, proposal_id: str) -> PlanProposal:
    p = adapt.get_proposal(db, trip, proposal_id)
    if p is None:
        raise HTTPException(status_code=404, detail="Proposal not found")
    return p


@router.post("/trips/{trip_id}/proposals/{proposal_id}/accept", name="acceptProposal",
             response_model=TripDetail,
             responses={404: {"model": Problem}, 409: {"model": EditProblem},
                        422: {"model": EditProblem}})
def accept_proposal(
    trip_id: str,
    proposal_id: str,
    request: Request,
    body: AcceptProposal | None = None,
    db: Session = Depends(get_session),
    user: User | None = Depends(optional_user),
    deps: EditDeps = Depends(get_edit_deps),
):
    """Applies the suggestion in one tap; the answer is the whole trip. 409 `proposal_stale`: the
    plan changed since (the suggestion is gone); 409 `proposal_gone`: it was answered or expired;
    422: it no longer fits. Accepting twice is safe."""
    trip = _get_trip(db, trip_id, user, _trip_token(request))
    proposal = _proposal(db, trip, proposal_id)
    try:
        updated = adapt.accept(db, trip, proposal, deps,
                               body.alternative_place_id if body else None)
    except adapt.ProposalGone as exc:
        return _problem(409, exc.code, trip.language)
    except EditRejected as exc:
        return _problem(422, exc.code, trip.language)
    fresh = load_trip(db, updated.id)
    assert fresh is not None
    return trip_detail(db, fresh)


@router.post("/trips/{trip_id}/proposals/{proposal_id}/decline", name="declineProposal",
             status_code=204, responses=NOT_FOUND)
def decline_proposal(
    trip_id: str,
    proposal_id: str,
    request: Request,
    db: Session = Depends(get_session),
    user: User | None = Depends(optional_user),
    cfg: RouteConfig = Depends(get_route_config),
) -> Response:
    """"Not now": the plan stays as it is and the same drop is not offered again."""
    trip = _get_trip(db, trip_id, user, _trip_token(request))
    adapt.decline(db, trip, _proposal(db, trip, proposal_id), cfg)
    return Response(status_code=204)


# --- best time -----------------------------------------------------------------------------------


def _place_weather_by_date(
    db: Session, cfg: RouteConfig, place: Place, trip: Trip | None, today: date
) -> tuple[list[tuple[date, int | None, DayWeather]], bool]:
    """(date, trip day index, the place's weather) for each candidate day, and whether any of it
    is a real forecast."""
    info = to_place_info(place)
    key, city = place_cell(cfg, info).key, city_cell(cfg).key
    snap = store.load_daily(db, [key, city])
    forecast = snap.get(key) or snap.get(city) or {}
    out: list[tuple[date, int | None, DayWeather]] = []
    if trip is not None and trip.start_date is not None:
        for d in trip.day_plans:
            if d.date is None or d.date < today:
                continue
            cell = (d.cell_weather or {}).get(key)
            w = day_weather_from_dict(cell) if cell else day_weather(d)
            out.append((d.date, d.day_index, forecast.get(d.date) or w))
        return out, any(w.source == "forecast" for _, _, w in out)
    horizon = cfg.adapt.best_time_days
    for i in range(horizon):
        d = today + timedelta(days=i)
        if d in forecast:
            out.append((d, None, forecast[d]))
    return out, bool(out)


@router.get("/places/{place_id}/best-time", name="getBestTime", response_model=BestTimeOut,
            responses=NOT_FOUND)
def get_best_time(
    place_id: int,
    request: Request,
    trip_id: str | None = Query(None, description="Use this trip's days; omit for the next week"),
    lang: Language = Query(Language.en, description="Language of the warnings; a trip overrides"),
    db: Session = Depends(get_session),
    user: User | None = Depends(optional_user),
    cfg: RouteConfig = Depends(get_route_config),
) -> BestTimeOut:
    """The best day and the best hours to visit this place by the weather and its opening hours,
    with mountain safety warnings (SSOT §5). Crowds join in phase 5."""
    place = db.get(Place, place_id)
    if place is None or not place.is_published:
        raise HTTPException(status_code=404, detail="Place not found")
    trip = _get_trip(db, trip_id, user, _trip_token(request)) if trip_id else None
    if trip is not None:
        lang = trip.language
    today = almaty_today()
    days, has_forecast = _place_weather_by_date(db, cfg, place, trip, today)
    info = to_place_info(place)
    key = place_cell(cfg, info).key
    hourly = store.load_hourly(db, [key, city_cell(cfg).key])
    hours = hourly.get(key) or hourly.get(city_cell(cfg).key) or []
    found = best_time(cfg, info, days, hours)

    def day_out(d) -> BestDayOut:  # noqa: ANN001
        return BestDayOut(
            date=d.date.isoformat(), day_index=d.index, condition=d.condition.value,
            score=round(d.score, 2),
            warnings=[SafetyWarning(code=c, text=safety_text(c, lang.value)) for c in d.warnings],
        )

    return BestTimeOut(
        best_day=day_out(found.best) if found.best else None,
        hours=BestHoursOut(start_minute=found.hours.start_min, end_minute=found.hours.end_min,
                           source=found.hours.source) if found.hours else None,
        days=[day_out(d) for d in found.days], from_trip=trip is not None, forecast=has_forecast,
    )


# --- push token ----------------------------------------------------------------------------------


@router.put("/me/push-token", name="setPushToken", status_code=204,
            responses={401: {"model": Problem}})
def set_push_token(
    body: PushTokenIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> Response:
    """The app registers its APNs token after the tourist allows notifications. A token that
    moves to another account (same phone, new sign-in) leaves the old one."""
    token = body.token.strip().lower()
    db.execute(update(User).where(User.apns_token == token, User.id != user.id)
               .values(apns_token=None))
    user.apns_token = token
    db.commit()
    return Response(status_code=204)


@router.delete("/me/push-token", name="clearPushToken", status_code=204,
               responses={401: {"model": Problem}})
def clear_push_token(user: User = Depends(current_user), db: Session = Depends(get_session)
                     ) -> Response:
    user.apns_token = None
    db.commit()
    return Response(status_code=204)

