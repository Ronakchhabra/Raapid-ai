"""ICD-10 lookup, risk calculator, coverage rules and the shared tool wrapper."""

from __future__ import annotations

import pytest

from app.agent.deps import AgentDeps
from app.skills import load_skill
from app.tools.base import ToolError
from app.tools.client import with_tools
from app.tools.coverage_check import CoverageFacts, evaluate
from app.tools.icd10_lookup import lookup
from app.tools.risk_calculator import calculate
from app.tools.server import build_server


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


async def invoke(settings, name, args):
    """Call a tool the way the agent does: through an MCP session."""

    async def work(tools):
        tool = next(t for t in tools if t.name == name)
        return await tool.ainvoke({"name": name, "args": args, "id": "1", "type": "tool_call"})

    return await with_tools(build_server(AgentDeps(settings, None, None, None)), work)


def record(message):
    return message.artifact["structured_content"]["record"]


async def test_the_server_lists_its_tools(offline_settings):
    async def work(tools):
        return {t.name for t in tools}

    names = await with_tools(build_server(AgentDeps(offline_settings, None, None, None)), work)
    assert names == {"search_documents", "icd10_lookup", "risk_score_calculator", "check_coverage_criteria"}
    # query_tables joins them once a spreadsheet is loaded; general_knowledge is never offered to the model
    assert set(load_skill("gather-evidence").allowed_tools) == names | {"query_tables"}


async def test_errors_become_structured_messages(offline_settings):
    message = await invoke(offline_settings, "risk_score_calculator", {"codes": ["X99"]})
    assert record(message)["status"] == "error" and "X99" in record(message)["result_summary"]


async def test_invalid_arguments_are_rejected_by_the_server(offline_settings):
    message = await invoke(offline_settings, "risk_score_calculator", {"codes": []})
    assert message.status == "error" and not message.artifact


async def test_slow_tool_times_out(offline_settings):
    slow = offline_settings.model_copy(update={"mock_tool_timeout": True, "tool_timeout_s": 0.05})
    message = await invoke(slow, "check_coverage_criteria", {"policy_id": "MP-CGM-014", "facts": {}})
    assert record(message)["status"] == "timeout"


async def test_simulated_tool_outage(offline_settings):
    broken = offline_settings.model_copy(update={"mock_tool_failure_rate": 1.0})
    message = await invoke(broken, "icd10_lookup", {"query": "I10"})
    assert record(message)["status"] == "error"
