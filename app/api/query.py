"""POST /api/query: the stateless endpoint (one question, one grounded JSON answer)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter

from app.api.deps import GeminiServices
from app.schemas.answer import GroundedAnswer
from app.schemas.api import QueryRequest

router = APIRouter(prefix="/api", tags=["query"])


@router.post("/query", response_model=GroundedAnswer)
async def query(body: QueryRequest, services: GeminiServices) -> GroundedAnswer:
    policy = body.phi_policy or services.settings.phi_policy
    # A stateless call cannot pause for a person, so "review" falls back to redaction.
    outcome = await services.runner.run(
        f"query:{uuid.uuid4().hex}",
        body.query,
        phi_policy="auto_redact" if policy == "review" else policy,
        prompt_version=body.prompt_version,
        mode=body.retrieval_mode,
    )
    return outcome.answer
