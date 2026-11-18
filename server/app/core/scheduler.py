"""Periodic jobs inside the API container (SSOT §13: APScheduler until Redis + Celery).

Phase 0 registers no jobs. Weather (phase 4), point expiry (phase 7) and push jobs are
added here with `scheduler.add_job(...)`, always in the Asia/Almaty time zone.
"""

import logging

from apscheduler.schedulers.background import BackgroundScheduler

log = logging.getLogger("jol.scheduler")

ALMATY_TZ = "Asia/Almaty"

scheduler = BackgroundScheduler(timezone=ALMATY_TZ)


def register_jobs() -> None:
    """Add periodic jobs here as phases land."""


def start_scheduler() -> None:
    if scheduler.running:
        return
    register_jobs()
    scheduler.start()
    log.info("Scheduler started with %d jobs", len(scheduler.get_jobs()))


def stop_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
