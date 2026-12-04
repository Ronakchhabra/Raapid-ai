"""Ingestion job status and the document record."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel


class JobStatus(StrEnum):
    QUEUED = "queued"
    EXTRACTING = "extracting"
    OCR = "ocr"
    CAPTIONING = "captioning"
    CHUNKING = "chunking"
    EMBEDDING = "embedding"
    READY = "ready"
    READY_WITH_WARNINGS = "ready_with_warnings"
    FAILED = "failed"


TERMINAL_STATUSES = (JobStatus.READY, JobStatus.READY_WITH_WARNINGS, JobStatus.FAILED)


class DocumentRecord(BaseModel):
    doc_id: str
    name: str
    file_type: str
    content_hash: str
    size_bytes: int
    status: JobStatus = JobStatus.QUEUED
    counts: dict[str, int] = {}
    warnings: list[str] = []
    error: str | None = None
    timings_ms: dict[str, float] = {}
    ingested_at: str | None = None
