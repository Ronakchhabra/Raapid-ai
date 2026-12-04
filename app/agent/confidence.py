"""Confidence score and human-review rules (spec 8.5). The weights are heuristic and not calibrated."""

from __future__ import annotations

from app.schemas.answer import Confidence

WEIGHTS = {"evidence": 0.35, "citation_support": 0.35, "self": 0.15, "tool_health": 0.15}
_SELF = {"low": 0.3, "medium": 0.6, "high": 0.9}


def level_for(score: float) -> str:
    return "high" if score >= 0.75 else "medium" if score >= 0.5 else "low"


def compute(
    evidence: float, claims_total: int, claims_verified: int, self_confidence: str, tool_statuses: list[str]
) -> Confidence:
    support = claims_verified / claims_total if claims_total else 0.0
    failed = sum(s != "ok" for s in tool_statuses)
    health = 1 - failed / len(tool_statuses) if tool_statuses else 1.0
    parts = {"evidence": evidence, "citation_support": support, "self": _SELF[self_confidence], "tool_health": health}
    score = round(sum(WEIGHTS[name] * value for name, value in parts.items()), 3)
    reasons = [
        f"top evidence score {evidence:.2f}",
        f"{claims_verified}/{claims_total} claims verified against their citations",
        f"model self-assessment {self_confidence}",
    ]
    if failed:
        reasons.append(f"{failed} of {len(tool_statuses)} tool calls failed")
    return Confidence(score=score, level=level_for(score), reasons=reasons)


def review_reasons(
    confidence: Confidence,
    dropped_claims: int,
    unresolved_errors: bool,
    phi_action: str,
    low_ocr_cited: bool,
    has_codes: bool,
    tool_failed: bool,
) -> list[str]:
    rules = [
        (confidence.level == "low", "low confidence"),
        (dropped_claims > 0, f"{dropped_claims} unsupported claim(s) removed"),
        (unresolved_errors, "output failed validation after repair"),
        (phi_action == "proceeded", "PHI was sent to the model on the user's decision"),
        (low_ocr_cited, "answer cites text read with low OCR confidence"),
        (has_codes, "suggested codes must be accepted by a certified coder"),
        (tool_failed, "a tool call failed"),
    ]
    return [reason for applies, reason in rules if applies]
