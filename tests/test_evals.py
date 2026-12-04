"""The evaluation checks themselves, run against the fake-backed corpus."""

from __future__ import annotations

from evals.common import check_item, golden_items, percentile, retrieval_metrics, run_item
from tests.fakes import done, grounded_draft, tool_call

SEARCH = tool_call("search_documents", {"query": "potassium MRN SYN-100487"})


async def test_interrupt_item_is_run_and_checked(services, chat):
    item = next(i for i in golden_items() if i["id"] == "E12")
    chat.script = [SEARCH, done(), grounded_draft()]
    outcome, interrupted = await run_item(services, item)
    checks = check_item(item, outcome, interrupted)
    assert interrupted and checks["interrupt"] and checks["status"] and checks["tools"]


async def test_multi_turn_item_carries_history(services, chat):
    item = next(i for i in golden_items() if i["id"] == "E13")
    chat.script = [
        SEARCH,
        done(),
        grounded_draft(),
        '{"standalone_query": "Why was glipizide stopped?"}',
        SEARCH,
        done(),
        grounded_draft(),
    ]
    outcome, interrupted = await run_item(services, item)
    assert not chat.script and not interrupted
    assert not check_item({**item, "expected_codes": ["Z99.9"]}, outcome, interrupted)["codes"]


def test_retrieval_metrics_and_percentiles(services):
    metrics = retrieval_metrics(services, golden_items(), "sparse")
    assert metrics["items"] == 11 and 0 <= metrics["mrr"] <= metrics["hit_at_k"] <= 1
    assert percentile([1, 2, 3, 4, 5], 50) == 3 and percentile([], 95) == 0
