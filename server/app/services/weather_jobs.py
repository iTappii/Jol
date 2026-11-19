"""The scheduled weather jobs (SSOT §5): current weather every 30 minutes, the hourly forecast
every 3 hours, the trip forecast every day at 21:00 Asia/Almaty.

Each job opens its own session, never raises (a failed run is logged and the next one tries again)
and uses the same functions as the CLI (`python -m app.cli weather-refresh ...`)."""

import logging
from datetime import date, datetime

from app.core.config import Settings, get_settings
from app.core.db import SessionLocal
from app.domain.trip.config import RouteConfig, get_route_config
from app.models.enums import SnapshotKind
from app.services import adapt, weather_store
from app.services.open_meteo import WeatherProvider, build_weather_provider
from app.services.osrm import OsrmMetrics
from app.services.plan_edit import EditDeps
from app.services.push import PushSender, build_push

log = logging.getLogger("jol.weather.jobs")


def _edit_deps(settings: Settings, cfg: RouteConfig) -> EditDeps:
    metrics = (
        OsrmMetrics(settings.osrm_url, cfg.travel.detour_factor, settings.osrm_timeout_s,
                    foot_url=settings.osrm_foot_url or None)
        if settings.osrm_url else None
    )
    return EditDeps(settings, cfg, metrics)


def run_current(provider: WeatherProvider | None = None, *, now: datetime | None = None) -> int:
    """Refreshes the current weather, then looks for rain over today's next points.
    Returns the number of new "indoor instead" suggestions."""
    settings, cfg = get_settings(), get_route_config()
    provider = provider or build_weather_provider(settings, cfg)
    now = now or adapt.now_almaty()
    created = 0
    with SessionLocal() as db:
        weather_store.refresh(db, provider, cfg, SnapshotKind.current, now.date(), now)
        for trip in adapt.active_trips(db, now.date()):
            if not any(d.date == now.date() for d in trip.day_plans):
                continue
            try:
                before = {p.id for p in adapt.open_proposals(db, trip.id)}
                made = adapt.evaluate_rain_now(db, trip, _edit_deps(settings, cfg), now)
                created += 1 if made is not None and made.id not in before else 0
            except Exception:
                db.rollback()
                log.exception("rain check failed for trip %s", trip.id)
    return created


def run_hourly(provider: WeatherProvider | None = None, *, now: datetime | None = None) -> bool:
    settings, cfg = get_settings(), get_route_config()
    provider = provider or build_weather_provider(settings, cfg)
    now = now or adapt.now_almaty()
    with SessionLocal() as db:
        return weather_store.refresh(db, provider, cfg, SnapshotKind.hourly, now.date(), now)


def run_daily(
    provider: WeatherProvider | None = None, sender: PushSender | None = None, *,
    now: datetime | None = None,
) -> dict[str, int]:
    """The 21:00 job: refresh the forecast, write it into the trips, look for days that got
    worse, send the evening push. Returns counts for the log."""
    settings, cfg = get_settings(), get_route_config()
    provider = provider or build_weather_provider(settings, cfg)
    sender = sender or build_push(settings)
    now = now or adapt.now_almaty()
    today: date = now.date()
    stats = {"trips": 0, "proposals": 0, "pushed": 0}
    with SessionLocal() as db:
        weather_store.refresh(db, provider, cfg, SnapshotKind.daily, today, now)
        adapt.apply_forecast(db, cfg, today)
        for trip in adapt.active_trips(db, today):
            stats["trips"] += 1
            try:
                made = adapt.evaluate_trip(db, trip, _edit_deps(settings, cfg), today, now)
                stats["proposals"] += len(made)
                stats["pushed"] += adapt.notify(db, made, sender, today)
            except Exception:
                db.rollback()
                log.exception("weather evaluation failed for trip %s", trip.id)
    log.info("daily weather: %s", stats)
    return stats


def _safe(job):  # noqa: ANN001, ANN202
    def run() -> None:
        try:
            job()
        except Exception:
            log.exception("weather job %s failed", job.__name__)
    run.__name__ = f"safe_{job.__name__}"
    return run


def register(scheduler, tz: str) -> None:  # noqa: ANN001
    from apscheduler.triggers.cron import CronTrigger
    from apscheduler.triggers.interval import IntervalTrigger

    common = {"coalesce": True, "max_instances": 1, "misfire_grace_time": 600,
              "replace_existing": True}
    scheduler.add_job(_safe(run_current), IntervalTrigger(minutes=30), id="weather_current",
                      **common)
    scheduler.add_job(_safe(run_hourly), IntervalTrigger(hours=3), id="weather_hourly", **common)
    scheduler.add_job(_safe(run_daily), CronTrigger(hour=21, minute=0, timezone=tz),
                      id="weather_daily", **common)
