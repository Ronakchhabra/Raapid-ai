"""Citation verifier: pure checks on a draft against what was actually retrieved and returned by tools."""

from __future__ import annotations

import re

from rapidfuzz import fuzz

from app.retrieval.retriever import RetrievedChunk
from app.schemas.answer import Claim, LLMDraft

QUOTE_MATCH_THRESHOLD = 85
MIN_QUOTE_CHARS = 3
MARKER = re.compile(r"\[(C\d+(?:\s*,\s*C\d+)*)\]")
# Anything in brackets that looks like it was meant as a citation.
CITATION_LIKE = re.compile(r"\[\s*[Cc]\s*\d[^\]\r\n]*\]")


def markers(text: str) -> list[str]:
    """Citation labels used in answer text, in order of first use. Accepts [C1] and [C1, C2]."""
    found = [label.strip() for group in MARKER.findall(text) for label in group.split(",")]
    return list(dict.fromkeys(found))


def malformed_markers(text: str) -> list[str]:
    """Bracketed citation attempts that `markers` would silently skip, such as [C7-C9] or [c2]."""
    return [token for token in CITATION_LIKE.findall(text) if not MARKER.fullmatch(token)]


def _normalise(text: str) -> str:
    return " ".join(re.sub(r"[|*_`#>]+", " ", text).lower().split())


def quote_supported(quote: str, chunk_text: str) -> bool:
    needle, haystack = _normalise(quote), _normalise(chunk_text)
    if len(needle) < MIN_QUOTE_CHARS or len(needle) > len(haystack) * 1.15:
        return False
    return needle in haystack or fuzz.partial_ratio(needle, haystack) >= QUOTE_MATCH_THRESHOLD


def claim_errors(claim: Claim, retrieved: dict[str, RetrievedChunk]) -> list[str]:
    if unknown := [c for c in claim.citation_ids if c not in retrieved]:
        return [f"Claim '{claim.statement}' cites unknown label(s) {', '.join(unknown)}."]
    if not any(quote_supported(claim.support_quote, retrieved[c].text) for c in claim.citation_ids):
        return [f"support_quote of claim '{claim.statement}' is not found in {', '.join(claim.citation_ids)}."]
    return []


def looked_up_codes(tool_data: list[dict]) -> dict[str, str]:
    """Code -> description for every icd10_lookup result of this turn."""
    return {
        row["code"]: row["description"]
        for item in tool_data
        if item["tool"] == "icd10_lookup"
        for row in item["data"].get("results", [])
    }


def validate_draft(draft: LLMDraft, retrieved: dict[str, RetrievedChunk], tool_data: list[dict]) -> list[str]:
    errors = [error for claim in draft.claims for error in claim_errors(claim, retrieved)]
    if unknown := [m for m in markers(draft.answer_markdown) if m not in retrieved]:
        errors.append(f"answer_markdown uses unknown citation label(s) {', '.join(unknown)}.")
    if malformed := malformed_markers(draft.answer_markdown):
        found = ", ".join(malformed)
        errors.append(f"answer_markdown has malformed citation marker(s) {found}; write [C1] or [C1, C2].")
    if draft.status != "refused":
        if not draft.claims:
            errors.append("An answered or partial reply needs at least one claim with a citation.")
        elif not markers(draft.answer_markdown):
            errors.append("answer_markdown has no [C#] citation markers.")
    elif not (draft.refusal_reason or "").strip():
        errors.append("A refusal needs a refusal_reason.")
    codes = looked_up_codes(tool_data)
    if invented := [c for c in draft.suggested_codes if c not in codes]:
        errors.append(f"suggested_codes {', '.join(invented)} did not come from an icd10_lookup result.")
    return errors
