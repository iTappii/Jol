"""Periodic jobs inside the API container (SSOT §13: APScheduler until Redis + Celery).

Weather (phase 4) is registered here; point expiry (phase 7) and the like are added the same way,
always in the Asia/Almaty time zone. One API container runs the scheduler: with several replicas
each would run every job, so put `SCHEDULER_ENABLED=false` on all but one.
"""

import logging

from apscheduler.schedulers.background import BackgroundScheduler

log = logging.getLogger("jol.scheduler")

ALMATY_TZ = "Asia/Almaty"

scheduler = BackgroundScheduler(timezone=ALMATY_TZ)


def register_jobs() -> None:
    """Add periodic jobs here as phases land."""
    from app.services import weather_jobs

    weather_jobs.register(scheduler, ALMATY_TZ)


def start_scheduler() -> None:
    if scheduler.running:
        return
    register_jobs()
    scheduler.start()
    log.info("Scheduler started with %d jobs", len(scheduler.get_jobs()))


def stop_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
