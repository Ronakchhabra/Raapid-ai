"""Request-scoped access to the shared services."""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import Depends, HTTPException, Request

from app.api.access import Permission, permissions
from app.services import Services

log = logging.getLogger(__name__)


def get_services(request: Request) -> Services:
    return request.app.state.services


def require_gemini(services: Annotated[Services, Depends(get_services)]) -> Services:
    """For endpoints that must call Gemini: fail early with a helpful message."""
    if services.requires_key and not services.settings.has_api_key:
        raise HTTPException(503, "GEMINI_API_KEY is not set. Add it to .env and restart the API.")
    return services


def require(permission: Permission):
    """A route dependency that admits only roles holding `permission`."""

    def check(request: Request, services: Annotated[Services, Depends(get_services)]) -> None:
        role = request.state.role
        if permission not in permissions(role, services.settings):
            detail = (
                "This deployment is read-only: documents cannot be added or removed."
                if services.settings.read_only
                else f"Your role ({role}) may not {permission} documents."
            )
            raise HTTPException(403, detail)
        audit = {"role": str(role), "action": str(permission), "path": request.url.path}
        log.info("document change allowed", extra=audit)

    return check


AnyServices = Annotated[Services, Depends(get_services)]
GeminiServices = Annotated[Services, Depends(require_gemini)]
