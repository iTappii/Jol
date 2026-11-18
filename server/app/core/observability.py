import logging

import sentry_sdk

from app import __version__
from app.core.config import Settings

log = logging.getLogger("jol")


def init_observability(settings: Settings) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    if settings.sentry_dsn:
        sentry_sdk.init(
            dsn=settings.sentry_dsn,
            environment=settings.environment,
            release=f"jol-server@{__version__}",
            traces_sample_rate=0.1,
        )
        log.info("Sentry enabled for %s", settings.environment)
