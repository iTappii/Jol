from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_SECRET = "change-me-local-only"


class Settings(BaseSettings):
    """All runtime configuration comes from environment variables (see .env.example)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "local"  # local | staging | production
    database_url: str = "postgresql+psycopg://jol:jol@localhost:5432/jol"

    # Admin (SQLAdmin) session signing key. Must be overridden outside local.
    secret_key: str = DEFAULT_SECRET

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

    # --- phase 2: sign-in -------------------------------------------------------------------
    access_token_minutes: int = 30
    refresh_token_days: int = 60
    email_code_minutes: int = 10
    # Audience of Apple identity tokens = the app's bundle id.
    apple_client_id: str = "kz.jol.app"
    apple_jwks_url: str = "https://appleid.apple.com/auth/keys"
    # Comma-separated OAuth client ids of the iOS app (Google Sign-In).
    google_client_ids: str = ""
    google_jwks_url: str = "https://www.googleapis.com/oauth2/v3/certs"
    # "console" logs the code (local, staging without SMTP); "smtp" sends it.
    email_sender: str = "console"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "JoL <no-reply@jol.kz>"

    # --- phase 2: route generation ------------------------------------------------------------
    open_meteo_url: str = "https://api.open-meteo.com/v1/forecast"
    open_meteo_timeout_s: float = 5.0
    nominatim_url: str = "https://nominatim.openstreetmap.org"
    nominatim_contact: str = "dev@jol.kz"  # goes into the User-Agent (OSM usage policy)
    # Base URL of an OSRM server (Table API). Empty = straight-line estimates with a detour factor.
    osrm_url: str = ""
    # osrm-routed ignores the profile in the URL: the profile is baked into the data it serves, so
    # driving and walking need two instances. Empty = no walking data (walking is estimated).
    osrm_foot_url: str = ""
    osrm_timeout_s: float = 5.0
    # auto = OR-Tools when installed, else the exact search; exact | ortools force one.
    route_solver: str = "auto"
    # Anonymous generation is open to the world: cap it per IP.
    rate_limit_generate_per_minute: int = 10
    rate_limit_auth_per_minute: int = 20

    # --- phase 3: "how to get there" -------------------------------------------------------------
    # Valhalla with transit tiles (GTFS). Empty = public transport is estimated, not routed.
    valhalla_url: str = ""
    valhalla_timeout_s: float = 8.0
    rate_limit_directions_per_minute: int = 60

    # --- phase 4: weather and push ---------------------------------------------------------------
    # Staging / demo only: a YAML file with forecasts to use instead of the real ones, e.g. "the
    # day after tomorrow is a storm". Ignored when ENVIRONMENT=production.
    weather_override_file: str = ""
    # APNs provider token: the .p8 key (PEM text, "\n" allowed), its key id and the team id. Empty
    # = pushes are only logged.
    apns_key: str = ""
    apns_key_id: str = ""
    apns_team_id: str = ""
    apns_topic: str = "kz.jol.app"  # the app's bundle id
    apns_sandbox: bool = False  # true for builds installed from Xcode

    @model_validator(mode="after")
    def _secret_must_be_set(self) -> "Settings":
        if self.environment not in ("local", "test") and self.secret_key == DEFAULT_SECRET:
            raise ValueError("SECRET_KEY must be set outside local/test environments")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
