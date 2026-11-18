from fastapi import APIRouter, Depends, HTTPException, Query
from geoalchemy2 import Geography
from sqlalchemy import cast, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.api.schemas import DishDetail, DishList, PlaceDetail, PlaceList, Problem
from app.api.serializers import dish_summary, now_almaty, place_detail, place_summary
from app.core.db import get_session
from app.domain.hours import is_open_at, try_parse
from app.models import Dish, Place
from app.models.enums import BudgetSegment, Language, PlaceCategory, WeatherType

router = APIRouter(tags=["places"])

NOT_FOUND = {404: {"model": Problem}}


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.get("/places", name="listPlaces", response_model=PlaceList)
def list_places(
    lang: Language = Language.en,
    q: str | None = Query(None, max_length=80, description="Search in names and tags"),
    category: PlaceCategory | None = None,
    weather_type: WeatherType | None = None,
    segment: BudgetSegment | None = None,
    open_now: bool = False,
    day_trip: bool | None = None,
    limit: int = Query(200, ge=1, le=500),
    offset: int = Query(0, ge=0),
    session: Session = Depends(get_session),
) -> PlaceList:
    """Published places for the map and lists. Filters match the Explore screen."""
    stmt = select(Place).where(Place.is_published.is_(True))
    if q and q.strip():
        term = q.strip()
        pattern = f"%{_escape_like(term)}%"
        stmt = stmt.where(
            or_(
                Place.name_en.ilike(pattern, escape="\\"),
                Place.name_ru.ilike(pattern, escape="\\"),
                Place.tags.any(term.lower()),
            )
        )
    if category is not None:
        stmt = stmt.where(Place.category == category)
    if weather_type is not None:
        stmt = stmt.where(Place.weather_type == weather_type)
    if segment is not None:
        stmt = stmt.where(Place.segment == segment)
    if day_trip is not None:
        stmt = stmt.where(Place.is_day_trip.is_(day_trip))
    stmt = stmt.order_by(Place.rating.desc().nulls_last(), Place.name_en)

    places = list(session.scalars(stmt))
    now = now_almaty()
    if open_now:
        # Opening hours are OSM strings; ~150–500 places make an in-process filter cheap.
        places = [
            p for p in places
            if (s := try_parse(p.opening_hours)) is not None and is_open_at(s, now)
        ]
    page = places[offset : offset + limit]
    return PlaceList(items=[place_summary(p, lang, now) for p in page], total=len(places))


@router.get("/places/nearby", name="listNearbyPlaces", response_model=PlaceList)
def list_nearby_places(
    lat: float = Query(ge=-90, le=90),
    lon: float = Query(ge=-180, le=180),
    radius_m: int = Query(3000, ge=50, le=100_000),
    lang: Language = Language.en,
    category: PlaceCategory | None = None,
    limit: int = Query(20, ge=1, le=100),
    session: Session = Depends(get_session),
) -> PlaceList:
    """Published places within `radius_m`, nearest first (PostGIS, geodesic metres)."""
    point = cast(func.ST_SetSRID(func.ST_MakePoint(lon, lat), 4326), Geography)
    distance = func.ST_Distance(Place.location, point).label("distance_m")
    stmt = (
        select(Place, distance)
        .where(Place.is_published.is_(True), func.ST_DWithin(Place.location, point, radius_m))
        .order_by(distance)
        .limit(limit)
    )
    if category is not None:
        stmt = stmt.where(Place.category == category)
    now = now_almaty()
    rows = session.execute(stmt).all()
    return PlaceList(
        items=[place_summary(p, lang, now, distance_m=d) for p, d in rows], total=len(rows)
    )


@router.get(
    "/places/{place_id}", name="getPlace", response_model=PlaceDetail, responses=NOT_FOUND
)
def get_place(
    place_id: int, lang: Language = Language.en, session: Session = Depends(get_session)
) -> PlaceDetail:
    place = session.scalar(
        select(Place)
        .where(Place.id == place_id, Place.is_published.is_(True))
        .options(selectinload(Place.dishes))
    )
    if place is None:
        raise HTTPException(status_code=404, detail="Place not found")
    return place_detail(place, lang, now_almaty())


@router.get("/dishes", name="listDishes", response_model=DishList)
def list_dishes(lang: Language = Language.en, session: Session = Depends(get_session)) -> DishList:
    dishes = session.scalars(select(Dish).order_by(Dish.name_en))
    return DishList(items=[dish_summary(d, lang) for d in dishes])


@router.get("/dishes/{dish_id}", name="getDish", response_model=DishDetail, responses=NOT_FOUND)
def get_dish(
    dish_id: int, lang: Language = Language.en, session: Session = Depends(get_session)
) -> DishDetail:
    """A dish and the published places that serve it."""
    dish = session.scalar(
        select(Dish).where(Dish.id == dish_id).options(selectinload(Dish.places))
    )
    if dish is None:
        raise HTTPException(status_code=404, detail="Dish not found")
    now = now_almaty()
    places = sorted(
        (p for p in dish.places if p.is_published), key=lambda p: -(p.rating or 0)
    )
    return DishDetail(
        **dish_summary(dish, lang).model_dump(),
        places=[place_summary(p, lang, now) for p in places],
    )
