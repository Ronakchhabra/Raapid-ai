"""ICD-10 lookup, risk calculator, coverage rules and the shared tool wrapper."""

from __future__ import annotations

import pytest

from app.tools.base import ToolError
from app.tools.coverage_check import CoverageFacts, check_coverage_criteria_tool, evaluate
from app.tools.icd10_lookup import icd10_lookup_tool, lookup
from app.tools.risk_calculator import calculate, risk_score_calculator_tool


def test_lookup_by_code_prefix_and_term():
    assert lookup("n18.4")[0]["description"].startswith("Chronic kidney disease, stage 4")
    assert {c["code"] for c in lookup("N18")} == {"N18.4", "N18.30"}
    assert "E11.22" in [c["code"] for c in lookup("type 2 diabetes with chronic kidney disease")]
    assert lookup("zzzzzz") == []


def test_risk_groups_count_once_and_hierarchy_applies():
    result = calculate(["E11.22", "E11.42", "N18.4"])
    assert result["total"] == pytest.approx(0.680)
    assert calculate(["E11.22", "E11.9", "N18.4", "N18.30"])["superseded_groups"] == ["CKD-3", "DM-SIMPLE"]
    assert calculate(["I10"])["total"] == 0
    with pytest.raises(ToolError):
        calculate(["X99"])


@pytest.mark.parametrize(
    "facts,overall",
    [
        ({"has_diabetes_diagnosis": True, "on_insulin": True, "months_since_last_visit": 0}, "met"),
        ({"has_diabetes_diagnosis": True, "problematic_hypoglycemia": True, "months_since_last_visit": 6}, "met"),
        ({"has_diabetes_diagnosis": True, "on_insulin": True, "months_since_last_visit": 7}, "not_met"),
        ({"has_diabetes_diagnosis": True, "on_insulin": False, "problematic_hypoglycemia": False}, "not_met"),
        ({"has_diabetes_diagnosis": True, "on_insulin": True}, "insufficient_information"),
    ],
)
def test_coverage_criteria(facts, overall):
    assert evaluate("MP-CGM-014", CoverageFacts(**facts))["overall"] == overall


async def invoke(tool, args):
    return await tool.ainvoke({"name": tool.name, "args": args, "id": "1", "type": "tool_call"})


async def test_errors_become_structured_messages(offline_settings):
    message = await invoke(risk_score_calculator_tool(offline_settings), {"codes": ["X99"]})
    assert message.artifact["record"]["status"] == "error" and "X99" in message.content


async def test_slow_tool_times_out(offline_settings):
    slow = offline_settings.model_copy(update={"mock_tool_timeout": True, "tool_timeout_s": 0.05})
    message = await invoke(check_coverage_criteria_tool(slow), {"policy_id": "MP-CGM-014", "facts": {}})
    assert message.artifact["record"]["status"] == "timeout"


async def test_simulated_tool_outage(offline_settings):
    broken = offline_settings.model_copy(update={"mock_tool_failure_rate": 1.0})
    message = await invoke(icd10_lookup_tool(broken), {"query": "I10"})
    assert message.artifact["record"]["status"] == "error"
