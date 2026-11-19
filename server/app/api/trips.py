"""Trips: generate (anonymous is fine), read, list, claim after sign-in, delete.

Access: the owner (Bearer access token) or, for a trip nobody has claimed yet, whoever holds its
claim token (`Authorization: Trip <token>`). Anything else is 404, never 403, so ids cannot be
probed.
"""

import hmac
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import current_user, optional_user
from app.api.schemas import Problem
from app.api.schemas_trip import (
    EditBatch,
    EditProblem,
    ReplacementList,
    ReplacementOut,
    TripDetail,
    TripList,
    TripListItem,
    TripRequest,
)
from app.api.serializers import now_almaty, place_summary
from app.api.trip_serializers import trip_detail
from app.core.config import Settings, get_settings
from app.core.db import get_session
from app.core.ratelimit import check_rate
from app.core.tokens import hash_token
from app.domain.trip.config import RouteConfig, get_route_config
from app.domain.trip.explain import edit_error_text
from app.models import DayPlan, Place, PlanItem, Trip, User
from app.services.geocode import Geocoder, Nominatim
from app.services.open_meteo import WeatherProvider, build_weather_provider
from app.services.osrm import OsrmMetrics
from app.services.plan_edit import (
    EditDeps,
    EditRejected,
    VersionConflict,
    apply_edits,
    replacements_for,
)
from app.services.trips import GenerationDeps, TripInputError, create_trip, load_trip

router = APIRouter(tags=["trips"])

NOT_FOUND = {404: {"model": Problem}}


class ClaimRequest(BaseModel):
    claim_token: str = Field(max_length=200)


# --- dependencies (overridden in tests) -----------------------------------------------------------


def get_weather(settings: Settings = Depends(get_settings),
                cfg: RouteConfig = Depends(get_route_config)) -> WeatherProvider:
    return build_weather_provider(settings, cfg)


def get_geocoder(settings: Settings = Depends(get_settings)) -> Geocoder:
    return Nominatim(settings)


def get_generation_deps(
    settings: Settings = Depends(get_settings),
    cfg: RouteConfig = Depends(get_route_config),
    weather: WeatherProvider = Depends(get_weather),
    geocoder: Geocoder = Depends(get_geocoder),
) -> GenerationDeps:
    # a fresh OsrmMetrics per request: it caches matrices of one trip and must not be shared
    metrics = (
        OsrmMetrics(settings.osrm_url, cfg.travel.detour_factor, settings.osrm_timeout_s,
                    foot_url=settings.osrm_foot_url or None)
        if settings.osrm_url else None
    )
    return GenerationDeps(settings, cfg, weather, geocoder, metrics)


def get_edit_deps(
    settings: Settings = Depends(get_settings),
    cfg: RouteConfig = Depends(get_route_config),
) -> EditDeps:
    metrics = (
        OsrmMetrics(settings.osrm_url, cfg.travel.detour_factor, settings.osrm_timeout_s,
                    foot_url=settings.osrm_foot_url or None)
        if settings.osrm_url else None
    )
    return EditDeps(settings, cfg, metrics)


# --- access ---------------------------------------------------------------------------------------


def _trip_token(request: Request) -> str | None:
    scheme, _, value = request.headers.get("authorization", "").partition(" ")
    return value.strip() or None if scheme.lower() == "trip" else None


def _can_access(trip: Trip, user: User | None, token: str | None) -> bool:
    if user is not None and trip.user_id == user.id:
        return True
    if trip.user_id is None and token and trip.claim_token_hash:
        return hmac.compare_digest(trip.claim_token_hash, hash_token(token))
    return False


def _get_trip(db: Session, trip_id: str, user: User | None, token: str | None) -> Trip:
    try:
        key = uuid.UUID(trip_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Trip not found") from None
    trip = load_trip(db, key)
    if trip is None or not _can_access(trip, user, token):
        raise HTTPException(status_code=404, detail="Trip not found")
    return trip


# --- endpoints ------------------------------------------------------------------------------------


@router.post("/trips/generate", name="generateTrip", response_model=TripDetail,
             responses={422: {"model": Problem}, 429: {"model": Problem}})
def generate_trip(
    body: TripRequest,
    request: Request,
    db: Session = Depends(get_session),
    user: User | None = Depends(optional_user),
    deps: GenerationDeps = Depends(get_generation_deps),
) -> TripDetail:
    """Builds the route from the onboarding answers (SSOT §4). No account needed: the answer holds
    a `claim_token` to keep the trip and attach it to an account when the tourist saves it."""
    check_rate(request, "generate", deps.settings.rate_limit_generate_per_minute)
    try:
        trip, token = create_trip(db, body, user, deps)
    except TripInputError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return trip_detail(db, load_trip(db, trip.id), claim_token=token)


@router.get("/trips", name="listTrips", response_model=TripList,
            responses={401: {"model": Problem}})
def list_trips(user: User = Depends(current_user), db: Session = Depends(get_session)) -> TripList:
    counts = (
        select(DayPlan.trip_id, func.count(PlanItem.id).label("n"))
        .join(PlanItem, PlanItem.day_plan_id == DayPlan.id)
        .group_by(DayPlan.trip_id).subquery()
    )
    rows = db.execute(
        select(Trip, func.coalesce(counts.c.n, 0))
        .outerjoin(counts, counts.c.trip_id == Trip.id)
        .where(Trip.user_id == user.id).order_by(Trip.created_at.desc())
    ).all()
    return TripList(items=[
        TripListItem(
            id=str(t.id), created_at=t.created_at,
            start_date=t.start_date.isoformat() if t.start_date else None, days_count=t.days,
            segment=t.segment, items_count=n,
        )
        for t, n in rows
    ])


@router.get("/trips/{trip_id}", name="getTrip", response_model=TripDetail, responses=NOT_FOUND)
def get_trip(
    trip_id: str,
    request: Request,
    db: Session = Depends(get_session),
    user: User | None = Depends(optional_user),
) -> TripDetail:
    return trip_detail(db, _get_trip(db, trip_id, user, _trip_token(request)))


@router.post("/trips/{trip_id}/claim", name="claimTrip", response_model=TripDetail,
             responses={401: {"model": Problem}, **NOT_FOUND})
def claim_trip(
    trip_id: str,
    body: ClaimRequest,
    db: Session = Depends(get_session),
    user: User = Depends(current_user),
) -> TripDetail:
    """Attaches an anonymous trip to the signed-in account ("Сохранить"). Idempotent."""
    try:
        key = uuid.UUID(trip_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Trip not found") from None
    trip = load_trip(db, key)
    if trip is None:
        raise HTTPException(status_code=404, detail="Trip not found")
    if trip.user_id == user.id:
        return trip_detail(db, trip)
    if not _can_access(trip, None, body.claim_token):
        raise HTTPException(status_code=404, detail="Trip not found")
    trip.user_id = user.id
    trip.claim_token_hash = None
    trip.saved_at = datetime.now(UTC)
    db.commit()
    return trip_detail(db, trip)


@router.delete("/trips/{trip_id}", name="deleteTrip", status_code=204, responses=NOT_FOUND)
def delete_trip(
    trip_id: str,
    request: Request,
    db: Session = Depends(get_session),
    user: User | None = Depends(optional_user),
) -> Response:
    db.delete(_get_trip(db, trip_id, user, _trip_token(request)))
    db.commit()
    return Response(status_code=204)


# --- phase 3: editing the plan ------------------------------------------------------------


def _problem(status: int, code: str, lang) -> JSONResponse:  # noqa: ANN001
    return JSONResponse(
        status_code=status, content={"code": code, "detail": edit_error_text(code, lang.value)}
    )


@router.post("/trips/{trip_id}/edits", name="editPlan", response_model=TripDetail,
             responses={404: {"model": Problem}, 409: {"model": EditProblem},
                        422: {"model": EditProblem}})
def edit_plan(
    trip_id: str,
    body: EditBatch,
    request: Request,
    db: Session = Depends(get_session),
    user: User | None = Depends(optional_user),
    deps: EditDeps = Depends(get_edit_deps),
):
    """Edits to the plan: replace, remove, add, move between days, change the day's budget
    segment or the way of getting between points, rebuild a day, mark points visited / skipped.

    The answer is the whole trip. 409 `version_conflict`: a day was changed after the version the
    app edited. 422: the change is not allowed or does not fit (`code` says why). Sending the same
    `client_id` again is safe."""
    trip = _get_trip(db, trip_id, user, _trip_token(request))
    try:
        updated = apply_edits(db, trip, body, deps)
    except VersionConflict:
        return _problem(409, "version_conflict", trip.language)
    except EditRejected as exc:
        return _problem(422, exc.code, trip.language)
    return trip_detail(db, updated)


@router.get("/trips/{trip_id}/items/{item_id}/replacements", name="getReplacements",
            response_model=ReplacementList,
            responses={404: {"model": Problem}, 422: {"model": EditProblem}})
def get_replacements(
    trip_id: str,
    item_id: int,
    request: Request,
    db: Session = Depends(get_session),
    user: User | None = Depends(optional_user),
    deps: EditDeps = Depends(get_edit_deps),
):
    """Up to three places that could take this stop's slot: the same kind, close by, open, and
    the day still works with them."""
    trip = _get_trip(db, trip_id, user, _trip_token(request))
    try:
        found = replacements_for(db, trip, item_id, deps)
    except EditRejected as exc:
        return _problem(422 if exc.code != "not_found" else 404, exc.code, trip.language)
    places = {
        p.id: p for p in db.scalars(select(Place).where(Place.id.in_([r.place_id for r in found])))
    } if found else {}
    now = now_almaty()
    return ReplacementList(items=[
        ReplacementOut(
            place=place_summary(places[r.place_id], trip.language, now), cost_kzt=r.cost_kzt,
            cost_delta_kzt=r.cost_delta_kzt, distance_m=r.distance_m,
            same_category=r.same_category,
        )
        for r in found if r.place_id in places
    ])
