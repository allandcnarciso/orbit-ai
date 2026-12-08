"""Single server bootstrap shared by every supported entry point (ADR-023 §9).

The lifetime lock is acquired before the application (and therefore before the
database engine and migrations) and released only after uvicorn returns, which
happens after the lifespan has shut down.
"""

from __future__ import annotations

import logging

import uvicorn

from orbit.api.app import create_app
from orbit.core.config import Settings
from orbit.core.instance import LifetimeLock, create_instance, lifetime_lock_path

_logger = logging.getLogger("orbit.core.bootstrap")


def run_server(settings: Settings) -> None:
    """Run the API in the foreground, holding the lifetime lock for this database."""

    instance = create_instance(settings)
    lock = LifetimeLock(lifetime_lock_path(settings))
    lock.acquire()
    _logger.info("instance %s holds %s", instance.instance_id, lock.path)
    try:
        app = create_app(settings, instance=instance)
        uvicorn.run(app, host=settings.host, port=settings.port, log_config=None)
    finally:
        lock.release()
