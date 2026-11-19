"""How to get there (SSOT §7): `GET /v1/directions`. Public, like the place list: it only reads
published places and returns routes between two points."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.api.schemas import Problem
from app.api.schemas_trip import DirectionsOut, OptionOut, PointOut, StepOut
from app.core.config import Settings, get_settings
from app.core.db import get_session
from app.core.ratelimit import check_rate
from app.domain.directions import DirectionsPlanner, RoadRouter, TransitRouter
from app.domain.hours import ALMATY
from app.domain.trip.config import RouteConfig, get_route_config
from app.domain.trip.types import Point
from app.models import Place
from app.models.enums import TravelMode
from app.services.routing import build_routers

router = APIRouter(tags=["directions"])


class Routers:
    def __init__(self, road: RoadRouter | None, transit: TransitRouter | None) -> None:
        self.road, self.transit = road, transit


def get_routers(
    settings: Settings = Depends(get_settings), cfg: RouteConfig = Depends(get_route_config)
) -> Routers:
    road, transit = build_routers(settings, cfg)
    return Routers(road, transit)


@router.get("/directions", name="getDirections", response_model=DirectionsOut,
            responses={404: {"model": Problem}, 429: {"model": Problem}})
def get_directions(
    request: Request,
    from_lat: float = Query(ge=-90, le=90),
    from_lon: float = Query(ge=-180, le=180),
    to_place_id: int = Query(description="A published place"),
    mode: str = Query("transit", pattern="^(walk|transit|taxi|car)$"),
    segment: str = Query("mid", pattern="^(economy|mid|premium)$",
                         description="Prices of tours and transfers follow the budget segment"),
    db: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    cfg: RouteConfig = Depends(get_route_config),
    routers: Routers = Depends(get_routers),
) -> DirectionsOut:
    """Route from a point to a place. Public transport gives route numbers and stops only when a
    transit router with timetable data is configured; otherwise it is an estimate (`estimated`).
    Far places (day trips, or too far for a city bus) come with tour / transfer / taxi options."""
    check_rate(request, "directions", settings.rate_limit_directions_per_minute)
    place = db.get(Place, to_place_id)
    if place is None or not place.is_published:
        raise HTTPException(status_code=404, detail="Place not found")
    planner = DirectionsPlanner(cfg, segment=segment, road=routers.road, transit=routers.transit)
    result = planner.plan(
        Point(from_lat, from_lon), Point(place.lat, place.lon), mode, far=place.is_day_trip,
        depart=datetime.now(ALMATY),
    )
    return DirectionsOut(
        mode=TravelMode(result.mode), minutes=result.minutes, distance_m=result.distance_m,
        cost_kzt=result.cost_kzt, estimated=result.estimated, source=result.source,
        steps=[StepOut(**vars(s)) for s in result.steps],
        path=[PointOut(lat=p.lat, lon=p.lon) for p in result.path],
        options=[OptionOut(mode=o.mode, minutes=o.minutes, cost_kzt=o.cost_kzt)
                 for o in result.options],
        advice=result.advice,
    )
