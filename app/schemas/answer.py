"""Answer contracts. The model produces only `LLMDraft`; the server assembles `GroundedAnswer`."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Level = Literal["low", "medium", "high"]


class Claim(BaseModel):
    statement: str
    citation_ids: list[str] = Field(min_length=1, description="Labels such as C1")
    support_quote: str = Field(description="Short verbatim span from a cited document")


class LLMDraft(BaseModel):
    status: Literal["answered", "partial", "refused"]
    answer_markdown: str = Field(description="Answer with [C#] markers")
    claims: list[Claim]
    suggested_codes: list[str] = Field(default_factory=list, description="Only codes returned by icd10_lookup")
    missing_information: list[str] = Field(default_factory=list)
    self_confidence: Level
    refusal_reason: str | None = None


class Citation(BaseModel):
    id: str
    chunk_id: str
    doc_id: str
    doc_name: str
    page: int | None = None
    sheet: str | None = None
    section: str = ""
    modality: str
    snippet: str
    image_url: str | None = None


class ImageRef(BaseModel):
    citation_id: str
    image_url: str
    caption: str


class ToolCallRecord(BaseModel):
    tool: str
    args: dict
    status: Literal["ok", "error", "timeout"]
    latency_ms: float
    result_summary: str


class SuggestedCode(BaseModel):
    code: str
    description: str
    evidence_citation_ids: list[str]


class Confidence(BaseModel):
    score: float
    level: Level
    reasons: list[str]


class PhiInfo(BaseModel):
    detected: bool = False
    entity_types: list[str] = []
    action: Literal["none", "allowed", "redacted", "proceeded", "cancelled"] = "none"


class Meta(BaseModel):
    prompt_version: str
    models: dict[str, str]
    latency_ms: dict[str, float]
    tokens_in: int
    tokens_out: int
    est_cost_usd: float | None
    retrieval_mode: str
    repair_attempts: int
    trace_id: str


class GroundedAnswer(BaseModel):
    status: Literal["answered", "partial", "refused", "needs_review", "cancelled"]
    answer: str
    claims: list[Claim] = []
    citations: list[Citation] = []
    images: list[ImageRef] = []
    tool_calls: list[ToolCallRecord] = []
    suggested_codes: list[SuggestedCode] = []
    confidence: Confidence
    missing_information: list[str] = []
    refusal_reason: str | None = None
    general_answer: str | None = None  # unverified general knowledge after a refusal; never grounded
    needs_human_review: bool
    review_reasons: list[str] = []
    phi: PhiInfo = PhiInfo()
    meta: Meta
