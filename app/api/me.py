"""GET /api/me: the caller's role and what it allows, so the page offers only what will work."""

from __future__ import annotations

from fastapi import APIRouter, Request

from app.api.access import permissions
from app.api.deps import AnyServices
from app.schemas.api import MeResponse

router = APIRouter(prefix="/api", tags=["access"])


@router.get("/me", response_model=MeResponse)
def me(request: Request, services: AnyServices) -> MeResponse:
    role = request.state.role
    return MeResponse(
        role=role, permissions=permissions(role, services.settings), sign_in_required=services.settings.has_access_codes
    )
