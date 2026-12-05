"""GET /api/health: configuration and dependency status. Never returns or logs the API key."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Request

from app.config import Settings
from app.llm import gemini
from app.schemas.api import HealthResponse

router = APIRouter(prefix="/api", tags=["health"])
log = logging.getLogger(__name__)


def _check_gemini(request: Request, settings: Settings) -> tuple[str, list[str]]:
    if not settings.has_api_key:
        return "missing_key", []
    # A successful model listing is cached for the life of the process; failures are retried next time.
    available: set[str] | None = getattr(request.app.state, "available_models", None)
    if available is None:
        try:
            available = gemini.list_available_models(settings)
        except Exception:
            log.warning("could not list Gemini models", exc_info=True)
            return "unreachable", []
        request.app.state.available_models = available
    missing = sorted({m for m in settings.configured_models().values() if m not in available})
    return ("bad_model", missing) if missing else ("ok", [])


@router.get("/health", response_model=HealthResponse)
def health(request: Request) -> HealthResponse:
    settings: Settings = request.app.state.settings
    gemini_status, missing = _check_gemini(request, settings)
    store = getattr(request.app.state, "store", None)
    qdrant_status, docs, chunks = "not_initialised", 0, 0
    if store is not None:
        try:
            chunks, docs, qdrant_status = store.count(), store.doc_count(), "ok"
        except Exception:
            log.error("qdrant health check failed", exc_info=True)
            qdrant_status = "error"
    healthy = gemini_status == "ok" and qdrant_status == "ok"
    return HealthResponse(
        status="ok" if healthy else "degraded",
        gemini=gemini_status,
        models=settings.configured_models(),
        missing_models=missing,
        qdrant=qdrant_status,
        docs=docs,
        chunks=chunks,
        read_only=settings.read_only,
    )
