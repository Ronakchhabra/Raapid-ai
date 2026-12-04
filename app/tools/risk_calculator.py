"""risk_score_calculator: sum mock coefficients, counting each risk group once (with a simple hierarchy)."""

from __future__ import annotations

from langchain_core.tools import BaseTool
from pydantic import BaseModel, Field

from app.config import Settings
from app.tools.base import ToolError, ToolResult, make_tool
from app.tools.icd10_lookup import code_table


def calculate(codes: list[str]) -> dict:
    table = code_table()
    by_code = {c["code"].lower(): c for c in table["codes"]}
    if unknown := [c for c in codes if c.strip().lower() not in by_code]:
        raise ToolError(f"unknown code(s): {', '.join(unknown)}")
    entries = [by_code[c.strip().lower()] for c in codes]
    groups: dict[str, dict] = {}
    for entry in entries:
        if entry["risk_group"] == "NONE":
            continue
        group = groups.setdefault(entry["risk_group"], {"coefficient": 0.0, "codes": []})
        group["coefficient"] = max(group["coefficient"], entry["coefficient"])
        group["codes"].append(entry["code"])
    dropped = {low for high in groups for low in table["supersedes"].get(high, [])} & set(groups)
    counted = {name: g for name, g in groups.items() if name not in dropped}
    return {
        "total": round(sum(g["coefficient"] for g in counted.values()), 3),
        "counted_groups": counted,
        "superseded_groups": sorted(dropped),
        "codes_without_risk_weight": [e["code"] for e in entries if e["risk_group"] == "NONE"],
        "note": "invented mock coefficients; not CMS-HCC values",
    }


class RiskArgs(BaseModel):
    codes: list[str] = Field(description="ICD-10-CM codes to combine", min_length=1)


def risk_score_calculator_tool(settings: Settings) -> BaseTool:
    def body(codes: list[str]) -> ToolResult:
        result = calculate(codes)
        return result, f"total {result['total']} over {len(result['counted_groups'])} risk group(s)", []

    return make_tool(
        "risk_score_calculator", "Combine mock risk coefficients for a list of ICD-10 codes.", RiskArgs, body, settings
    )
