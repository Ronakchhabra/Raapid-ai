"""FastAPI application factory."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import health
from app.config import Settings, get_settings
from app.logging import new_trace_id, setup_logging

log = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        setup_logging(settings.log_content)
        settings.data_path.mkdir(parents=True, exist_ok=True)
        if not settings.has_api_key:
            log.warning("GEMINI_API_KEY is not set; chat and ingestion are disabled until it is added to .env")
        yield

    app = FastAPI(title="RAAPID Grounded Clinical RAG", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings

    @app.middleware("http")
    async def add_trace_id(request, call_next):
        trace_id = new_trace_id()
        response = await call_next(request)
        response.headers["x-trace-id"] = trace_id
        return response

    app.include_router(health.router)
    return app


app = create_app()
