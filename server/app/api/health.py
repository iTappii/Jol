from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import __version__
from app.core.config import get_settings
from app.core.db import get_session

router = APIRouter(tags=["health"])


class Health(BaseModel):
    status: str
    version: str
    environment: str


@router.get("/health", name="getHealth", response_model=Health)
def get_health() -> Health:
    """Liveness: the process is up. Used by the iOS app and the load balancer."""
    return Health(status="ok", version=__version__, environment=get_settings().environment)


@router.get(
    "/health/ready",
    name="getReadiness",
    response_model=Health,
    responses={503: {"model": Health}},
)
def get_readiness(response: Response, session: Session = Depends(get_session)) -> Health:
    """Readiness: the database (with PostGIS) answers."""
    env = get_settings().environment
    try:
        session.execute(text("SELECT postgis_version()"))
    except Exception:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return Health(status="db_unavailable", version=__version__, environment=env)
    return Health(status="ok", version=__version__, environment=env)
