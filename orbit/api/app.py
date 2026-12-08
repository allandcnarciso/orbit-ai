"""FastAPI application factory and lifecycle management."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from orbit import __version__
from orbit.api.errors import install_exception_handlers
from orbit.api.middleware import RequestContextMiddleware
from orbit.api.routes import api_router
from orbit.api.routes import health as health_routes
from orbit.chat.engine import ConversationEngine
from orbit.conversations.repository import ConversationRepository
from orbit.core.config import APP_NAME, Settings, get_settings
from orbit.core.instance import ServerInstance, create_instance
from orbit.core.logging import configure_logging
from orbit.providers.registry import build_registry
from orbit.storage.db import Database, run_migrations
from orbit.storage.system_state import SystemStateStore

_logger = logging.getLogger("orbit.api.lifecycle")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    settings.ensure_directories()
    configure_logging(settings)

    instance: ServerInstance | None = getattr(app.state, "instance", None)
    if instance is None:
        # Embedded usage (tests, ASGI transports) is outside the exclusivity
        # contract: no lock is taken, and an unsupported database yields an
        # empty identity instead of failing the request path.
        instance = create_instance(settings, require_supported=False)
        app.state.instance = instance

    database = Database(settings)
    app.state.db = database
    providers = build_registry(settings)
    app.state.providers = providers
    app.state.engine = ConversationEngine(
        database.session_factory,
        providers,
        generation_timeout_seconds=settings.generation_timeout_seconds,
        max_output_tokens=settings.max_output_tokens,
    )
    try:
        if settings.auto_migrate:
            await asyncio.to_thread(run_migrations, settings)
        await database.ping()

        # Recovery must complete before the app accepts requests; it is idempotent.
        async with database.session_factory() as session:
            recovery = await ConversationRepository(session).recover_interrupted()
            await session.commit()
        if recovery.messages_recovered or recovery.locks_cleared:
            _logger.warning(
                "Recovered interrupted generations (messages=%s, locks=%s)",
                recovery.messages_recovered,
                recovery.locks_cleared,
            )

        started_at = datetime.now(tz=UTC)
        app.state.started_at = started_at
        await SystemStateStore(database.session_factory).set(
            "last_started_at", started_at.isoformat()
        )
        _logger.info(
            "ORBIT AI %s started (env=%s, data_dir=%s)",
            __version__,
            settings.env,
            settings.data_dir,
        )
        yield
    finally:
        await app.state.engine.shutdown()
        await providers.aclose()
        await database.dispose()
        _logger.info("ORBIT AI stopped")


def create_app(
    settings: Settings | None = None,
    *,
    instance: ServerInstance | None = None,
) -> FastAPI:
    """Build the ORBIT AI FastAPI application.

    The factory is shared by the server bootstrap and by embedded usage (tests,
    ASGI transports). Embedded callers get an instance identity but take no
    lifetime lock, which is owned by :func:`orbit.core.bootstrap.run_server`.
    """
    resolved = settings or get_settings()
    configure_logging(resolved)

    app = FastAPI(
        title=APP_NAME,
        version=__version__,
        description=(
            "Open-source Agentic AI Harness. One Harness. Any Model. Infinite Possibilities."
        ),
        docs_url="/docs" if resolved.docs_enabled else None,
        redoc_url=None,
        openapi_url="/openapi.json" if resolved.docs_enabled else None,
        lifespan=lifespan,
    )
    app.state.settings = resolved
    app.state.instance = instance

    app.add_middleware(RequestContextMiddleware)
    if resolved.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=resolved.cors_origins,
            allow_credentials=False,
            allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Content-Type", "Authorization", "X-Request-ID"],
        )

    install_exception_handlers(app)
    app.include_router(health_routes.router)
    app.include_router(api_router, prefix=resolved.api_prefix)
    return app
