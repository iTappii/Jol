from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.routing import APIRoute

from app import __version__
from app.admin import setup_admin
from app.api import api_router
from app.api.health import router as health_router
from app.api.openapi import install_openapi
from app.core.config import get_settings
from app.core.observability import init_observability
from app.core.scheduler import start_scheduler, stop_scheduler


def _operation_id(route: APIRoute) -> str:
    # Route `name` is the operationId, e.g. "listPlaces" -> client.listPlaces(...) in Swift.
    return route.name


def create_app() -> FastAPI:
    settings = get_settings()
    init_observability(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if settings.scheduler_enabled:
            start_scheduler()
        yield
        stop_scheduler()

    app = FastAPI(
        title="JoL API",
        version=__version__,
        description="API for the JoL iOS app. Source of the generated Swift client.",
        lifespan=lifespan,
        generate_unique_id_function=_operation_id,
    )
    app.include_router(health_router)
    app.include_router(api_router)
    install_openapi(app)
    setup_admin(app)
    return app


app = create_app()
