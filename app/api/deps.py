"""Request-scoped access to the shared services."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException, Request

from app.services import Services


def get_services(request: Request) -> Services:
    return request.app.state.services


def require_gemini(services: Annotated[Services, Depends(get_services)]) -> Services:
    """For endpoints that must call Gemini: fail early with a helpful message."""
    if services.requires_key and not services.settings.has_api_key:
        raise HTTPException(503, "GEMINI_API_KEY is not set. Add it to .env and restart the API.")
    return services


AnyServices = Annotated[Services, Depends(get_services)]
GeminiServices = Annotated[Services, Depends(require_gemini)]
