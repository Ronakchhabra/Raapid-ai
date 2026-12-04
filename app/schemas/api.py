"""Request and response models for the HTTP API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    # "unreachable" extends the spec: the key is present but the model list could not be fetched.
    gemini: Literal["ok", "missing_key", "bad_model", "unreachable"]
    models: dict[str, str]
    missing_models: list[str] = []
    qdrant: str
    docs: int
    chunks: int
