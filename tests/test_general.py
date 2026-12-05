"""The optional general-knowledge reply: only after a refusal, kept apart and flagged."""

import json

from tests.fakes import done, grounded_draft, tool_call

SEARCH = tool_call("search_documents", {"query": "metformin dose"})
REFUSAL = json.dumps(
    {
        "status": "refused",
        "answer_markdown": "Not in the documents.",
        "claims": [],
        "self_confidence": "low",
        "refusal_reason": "No dosing guidance.",
    }
)


async def ask(services, on: bool):
    services.runner.deps.settings = services.settings.model_copy(update={"general_fallback": on})
    outcome = await services.runner.run("general-test", "What is the metformin dose?", phi_policy="allow")
    return outcome.answer


async def test_off_by_default(services, chat):
    chat.script = [SEARCH, done(), REFUSAL]
    answer = await ask(services, False)
    assert answer.status == "refused" and answer.general_answer is None and not chat.script
    assert [c.tool for c in answer.tool_calls] == ["search_documents"]


async def test_a_refusal_gains_a_separate_flagged_reply(services, chat):
    chat.script = [SEARCH, done(), REFUSAL, "Metformin is a diabetes medicine [C1]. Confirm with a reference."]
    answer = await ask(services, True)
    assert answer.status == "refused" and not answer.citations and not answer.claims
    assert answer.general_answer == "Metformin is a diabetes medicine . Confirm with a reference."
    assert answer.needs_human_review and "not from the documents" in answer.review_reasons[-1]
    assert [(c.tool, c.status) for c in answer.tool_calls][-1] == ("general_knowledge", "ok")


async def test_a_grounded_answer_never_gets_one(services, chat):
    chat.script = [SEARCH, done(), grounded_draft()]
    answer = await ask(services, True)
    assert answer.status == "answered" and answer.general_answer is None and not chat.script


async def test_a_failure_leaves_the_refusal_intact(services, chat):
    chat.script = [SEARCH, done(), REFUSAL, RuntimeError("boom")]
    answer = await ask(services, True)
    assert answer.status == "refused" and answer.general_answer is None
    assert (answer.tool_calls[-1].tool, answer.tool_calls[-1].status) == ("general_knowledge", "error")
