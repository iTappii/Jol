from fastapi import APIRouter

from app.api import auth, config, directions, places, trips, weather

api_router = APIRouter(prefix="/v1")
api_router.include_router(config.router)
api_router.include_router(places.router)
api_router.include_router(auth.router)
api_router.include_router(trips.router)
api_router.include_router(directions.router)
api_router.include_router(weather.router)
