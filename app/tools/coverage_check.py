"""check_coverage_criteria: evaluate structured patient facts against a mock coverage policy."""

from __future__ import annotations

import asyncio
import json
import time
from functools import lru_cache
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field

from app.config import Settings
from app.tools.base import ToolError, ToolReply, ToolResult, run_tool
from app.tools.icd10_lookup import DATA_DIR


@lru_cache
def policy_table() -> dict:
    return json.loads((DATA_DIR / "coverage_rules.json").read_text(encoding="utf-8"))


class CoverageFacts(BaseModel):
    """Facts taken from retrieved documents. Leave a fact unset when the documents do not state it."""

    has_diabetes_diagnosis: bool | None = None
    on_insulin: bool | None = None
    problematic_hypoglycemia: bool | None = None
    months_since_last_visit: float | None = Field(default=None, description="Months between last visit and order")
    prescribed_per_fda_indications: bool | None = None


def _evaluate_criterion(criterion: dict, facts: dict) -> str:
    if "max_value" in criterion:
        ((name, limit),) = criterion["max_value"].items()
        value = facts.get(name)
        return "unknown" if value is None else ("met" if value <= limit else "not_met")
    values = [facts.get(name) for name in criterion["any_of"]]
    if any(values):
        return "met"
    return "unknown" if None in values else "not_met"


def evaluate(policy_id: str, facts: CoverageFacts) -> dict:
    policy = policy_table().get(policy_id.strip().upper())
    if policy is None:
        raise ToolError(f"unknown policy '{policy_id}'; available: {', '.join(policy_table())}")
    results = [
        {
            "id": c["id"],
            "criterion": c["text"],
            "result": _evaluate_criterion(c, facts.model_dump()),
            "advisory": c.get("advisory", False),
        }
        for c in policy["criteria"]
    ]
    required = [r["result"] for r in results if not r["advisory"]]
    if "not_met" in required or any(r["result"] == "not_met" for r in results):
        overall = "not_met"
    elif "unknown" in required:
        overall = "insufficient_information"
    else:
        overall = "met"
    return {
        "policy_id": policy_id.strip().upper(),
        "overall": overall,
        "criteria": results,
        "not_required": policy["not_required"],
    }


def register(server: FastMCP, settings: Settings) -> None:
    @server.tool(description="Check patient facts against a coverage policy's criteria.")
    async def check_coverage_criteria(
        policy_id: Annotated[str, Field(description="Policy identifier, e.g. MP-CGM-014")],
        facts: CoverageFacts,
    ) -> ToolReply:
        def body() -> ToolResult:
            if settings.mock_tool_timeout:
                time.sleep(settings.tool_timeout_s + 0.5)  # demonstrates the timeout path
            result = evaluate(policy_id, facts)
            return result, f"{result['policy_id']}: {result['overall']}", []

        args = {"policy_id": policy_id, "facts": facts}
        return await run_tool("check_coverage_criteria", args, lambda: asyncio.to_thread(body), settings.tool_timeout_s)
