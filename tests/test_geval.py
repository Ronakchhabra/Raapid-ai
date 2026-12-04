"""The custom G-Eval metric with a scripted judge."""

from __future__ import annotations

import json
import sys

from evals.common import ROOT, golden_items, run_item

sys.path.insert(0, str(ROOT / "evals"))

from run_geval import UNSUPPORTED_CAP, Verdict, case_for, evaluate_case, report  # noqa: E402

from tests.fakes import done, grounded_draft, tool_call  # noqa: E402


def scripted(*replies):
    queue = list(replies)

    def judge(messages: list) -> Verdict:
        reply = queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        score, unsupported = reply
        return Verdict(step_findings=["ok"], unsupported_statements=unsupported, reasoning="r", score=score)

    return judge


def test_score_is_the_mean_of_samples():
    result = evaluate_case("case", scripted((9, []), (8, []), (10, [])), samples=3)
    assert result["score"] == 0.9 and result["passed"] and result["spread"] == 2


def test_flagged_unsupported_statements_cap_the_score():
    result = evaluate_case("case", scripted((10, ["invented dose"])), samples=1)
    assert result["score"] == UNSUPPORTED_CAP / 10 and not result["passed"]
    assert result["unsupported_statements"] == ["invented dose"]


def test_failed_samples_are_dropped_and_total_failure_is_not_a_zero():
    partial = evaluate_case("case", scripted(RuntimeError("quota"), (8, [])), samples=2)
    assert partial["score"] == 0.8 and partial["samples"] == 1 and partial["errors"]
    missing = evaluate_case("case", scripted(RuntimeError("quota")), samples=1)
    assert missing["score"] is None and missing["passed"] is None
    summary, markdown = report([{"id": "E01", "status": "answered", **missing}], 0.7)
    assert summary == "not measured" and "not measured" in markdown


async def test_judge_sees_evidence_tool_results_and_answer(services, chat):
    item = next(i for i in golden_items() if i["id"] == "E08")
    codes = ["E11.22", "E11.42", "N18.4"]
    chat.script = [
        tool_call("search_documents", {"query": "mock risk reference coefficient"}),
        tool_call("risk_score_calculator", {"codes": codes}, "call-2"),
        done(),
        grounded_draft(),
    ]
    outcome, _ = await run_item(services, item)
    case = json.loads(case_for(item, outcome))
    assert case["EVIDENCE"]["documents"] and case["EVIDENCE"]["tool_results"][0]["tool"] == "risk_score_calculator"
    assert case["ANSWER"]["status"] == "answered" and case["REFERENCE"].startswith("0.680")
