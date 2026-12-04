"""icd10_lookup: code or term -> code, description and mock risk group."""

from __future__ import annotations

import json
import random
from functools import lru_cache
from pathlib import Path

from langchain_core.tools import BaseTool
from pydantic import BaseModel, Field
from rapidfuzz import fuzz

from app.config import Settings
from app.tools.base import ToolError, ToolResult, make_tool

DATA_DIR = Path(__file__).resolve().parent / "data"
_MIN_TERM_SCORE = 60
_MAX_RESULTS = 6


@lru_cache
def code_table() -> dict:
    return json.loads((DATA_DIR / "icd10_mock.json").read_text(encoding="utf-8"))


def lookup(query: str) -> list[dict]:
    query = query.strip()
    codes = code_table()["codes"]
    if exact := [c for c in codes if c["code"].lower() == query.lower()]:
        return exact
    if prefix := [c for c in codes if c["code"].lower().startswith(query.lower())]:
        return prefix[:_MAX_RESULTS]
    scored = [(fuzz.token_set_ratio(query.lower(), c["description"].lower()), c) for c in codes]
    matches = sorted((s for s in scored if s[0] >= _MIN_TERM_SCORE), key=lambda s: s[0], reverse=True)
    return [c for _, c in matches[:_MAX_RESULTS]]


class LookupArgs(BaseModel):
    query: str = Field(description="An ICD-10-CM code (e.g. N18.4) or a condition name")


def icd10_lookup_tool(settings: Settings) -> BaseTool:
    def body(query: str) -> ToolResult:
        if random.random() < settings.mock_tool_failure_rate:
            raise ToolError("the code service is unavailable (simulated failure)")
        results = lookup(query)
        summary = ", ".join(c["code"] for c in results) or "no matching code"
        return {"results": results, "note": "mock reference data"}, summary, []

    return make_tool("icd10_lookup", "Look up ICD-10-CM codes by code or condition name.", LookupArgs, body, settings)
