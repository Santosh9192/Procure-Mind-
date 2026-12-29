"""FastAPI application factory and entry point."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.db.session import engine
from app.middleware.rate_limit import RateLimitMiddleware
from app.middleware.request_context import RequestContextMiddleware
from app.middleware.security_headers import SecurityHeadersMiddleware

logger = logging.getLogger("procuremind.app")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    logger.info(
        "application.starting",
        extra={
            "event": "application.starting",
            "environment": settings.environment,
            "version": settings.app_version,
        },
    )
    # Fail fast when PostgreSQL is unreachable.
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        logger.exception("database.connection_failed", extra={"event": "database.connection_failed"})
        raise RuntimeError(
            "Cannot connect to PostgreSQL. Check DATABASE_URL and that the database server is running."
        ) from None
    logger.info("database.connected", extra={"event": "database.connected"})
    try:
        yield
    finally:
        engine.dispose()
        logger.info("application.stopped", extra={"event": "application.stopped"})


def create_app() -> FastAPI:
    configure_logging()
    settings = get_settings()
    problems = settings.production_problems()
    if problems:
        raise RuntimeError("Unsafe production configuration: " + " ".join(problems))

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "ProcureMind procurement intelligence backend. "
            "All business endpoints are versioned under " + settings.api_v1_prefix + "."
        ),
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RateLimitMiddleware)
    # Added last so it wraps everything and logs every request.
    app.add_middleware(RequestContextMiddleware)

    register_exception_handlers(app)
    app.include_router(api_router, prefix=settings.api_v1_prefix)
    return app


app = create_app()
