from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All runtime configuration comes from environment variables (see .env.example)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "local"  # local | staging | production
    database_url: str = "postgresql+psycopg://jol:jol@localhost:5432/jol"

    # Admin (SQLAdmin) session signing key. Must be overridden outside local.
    secret_key: str = "change-me-local-only"

    # Background jobs (APScheduler). Off in tests.
    scheduler_enabled: bool = True

    # Observability
    sentry_dsn: str | None = None

    # S3-compatible storage (MinIO locally)
    s3_endpoint_url: str = "http://localhost:9000"
    s3_public_url: str = "http://localhost:9000"
    s3_bucket: str = "jol"
    s3_access_key: str = "jol"
    s3_secret_key: str = "jol-secret"

    # Map tiles (go-pmtiles serving the Almaty extract). Public base URL the app can reach.
    tiles_public_url: str = "http://localhost:8080"
    tiles_archive: str = "almaty"
    map_glyphs_url: str = (
        "https://protomaps.github.io/basemaps-assets/fonts/{fontstack}/{range}.pbf"
    )

    # Public base URL of this API (used to build absolute URLs, e.g. style.json).
    api_public_url: str = "http://localhost:8000"

    # Static currency rates: how many units of currency equal 1 KZT is awkward, so we
    # store KZT per 1 unit of currency. Calibrated by hand until a rates job exists.
    kzt_per_usd: float = 505.0
    kzt_per_eur: float = 545.0
    kzt_per_rub: float = 6.3

    # Overpass API for the OSM import (run manually, needs network).
    overpass_url: str = "https://overpass-api.de/api/interpreter"


@lru_cache
def get_settings() -> Settings:
    return Settings()
