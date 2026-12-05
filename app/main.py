"""FastAPI application factory."""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api import chat, documents, health, me, query
from app.api.access import AccessGuard
from app.config import REPO_ROOT, Settings, get_settings
from app.llm.gemini import GeminiUnavailableError, MissingApiKeyError
from app.logging import new_trace_id, setup_logging, trace_id_var
from app.services import Services, build_services
from app.tools.server import build_server

log = logging.getLogger(__name__)


def _prepare(services: Services, ingest_samples: bool) -> None:
    """Background start-up work: load local models, then index the sample corpus into an empty store."""
    try:
        services.warm_up()
        if ingest_samples and services.store.count() == 0:
            for path in sorted((REPO_ROOT / "sample_docs").glob("*.*")):
                services.pipeline.ingest_path(path)
    except Exception:
        log.error("start-up preparation failed", exc_info=True)


def create_app(settings: Settings | None = None, services: Services | None = None) -> FastAPI:
    settings = settings or (services.settings if services else get_settings())

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        setup_logging(settings.log_content)
        settings.data_path.mkdir(parents=True, exist_ok=True)
        app.state.services = services or build_services(settings)
        app.state.store = app.state.services.store
        if not settings.has_api_key:
            log.warning("GEMINI_API_KEY is not set; chat and ingestion are disabled until it is added to .env")
        if services is None:  # injected services (tests) manage their own start-up
            ingest = settings.has_api_key and settings.auto_ingest_samples
            threading.Thread(target=_prepare, args=(app.state.services, ingest), daemon=True).start()
        sweeper = asyncio.create_task(app.state.services.sessions.run_sweeper())
        try:
            if settings.mcp_http:
                mcp = build_server(app.state.services.runner.deps)
                app.router.routes.extend(mcp.streamable_http_app().routes)
                async with mcp.session_manager.run():
                    yield
            else:
                yield
        finally:
            sweeper.cancel()
            app.state.store.close()

    app = FastAPI(title="RAAPID Grounded Clinical RAG", version="1.0.0", lifespan=lifespan)
    app.state.settings = settings
    app.middleware("http")(AccessGuard(settings))  # added first, so the trace id wraps its replies too

    @app.middleware("http")
    async def add_trace_id(request: Request, call_next):
        trace_id = new_trace_id()
        try:
            response = await call_next(request)
        except Exception:
            # Logged without request content; the caller gets an id to quote.
            log.error("unhandled error", extra={"path": request.url.path}, exc_info=True)
            response = JSONResponse({"detail": "Internal error.", "trace_id": trace_id}, status_code=500)
        response.headers["x-trace-id"] = trace_id
        return response

    @app.exception_handler(MissingApiKeyError)
    async def missing_key(request: Request, exc: MissingApiKeyError) -> JSONResponse:
        return JSONResponse({"detail": str(exc), "trace_id": trace_id_var.get()}, status_code=503)

    @app.exception_handler(GeminiUnavailableError)
    async def unavailable(request: Request, exc: GeminiUnavailableError) -> JSONResponse:
        body = {"detail": str(exc), "retry_after": exc.retry_after, "trace_id": trace_id_var.get()}
        return JSONResponse(body, status_code=503, headers={"Retry-After": str(exc.retry_after)})

    for module in (health, me, documents, chat, query):
        app.include_router(module.router)
    return app


app = create_app()
