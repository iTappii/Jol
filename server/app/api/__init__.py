from fastapi import APIRouter

from app.api import config, places

api_router = APIRouter(prefix="/v1")
api_router.include_router(config.router)
api_router.include_router(places.router)
