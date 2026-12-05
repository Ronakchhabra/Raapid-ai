"""Request and response models for the HTTP API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.guardrails.phi import PhiEntity
from app.retrieval.retriever import RetrievalMode
from app.schemas.ingestion import JobStatus


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    # "unreachable" extends the spec: the key is present but the model list could not be fetched.
    gemini: Literal["ok", "missing_key", "bad_model", "unreachable"]
    models: dict[str, str]
    missing_models: list[str] = []
    qdrant: str
    docs: int
    chunks: int
    read_only: bool = False


class QueryRequest(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    retrieval_mode: RetrievalMode = "hybrid_rerank"
    prompt_version: Literal["v1", "v2", "v3"] | None = None
    phi_policy: Literal["review", "auto_redact", "allow"] | None = None


class ChatRequest(BaseModel):
    session_id: str
    message: str = Field(min_length=1, max_length=4000)
    retrieval_mode: RetrievalMode = "hybrid_rerank"


class ResumeRequest(BaseModel):
    session_id: str
    turn_id: str
    decision: Literal["redact", "proceed", "cancel"]


class MeResponse(BaseModel):
    role: Literal["viewer", "editor", "admin"]
    permissions: list[Literal["ask", "upload", "delete"]]
    sign_in_required: bool


class SessionResponse(BaseModel):
    session_id: str
    ttl_minutes: int


class PhiReview(BaseModel):
    type: str
    entities: list[PhiEntity]
    redacted_preview: str


class InterruptResponse(BaseModel):
    status: Literal["interrupt"] = "interrupt"
    turn_id: str
    review: PhiReview


class UploadResult(BaseModel):
    doc_id: str | None
    name: str
    job_status: JobStatus
    error: str | None = None
