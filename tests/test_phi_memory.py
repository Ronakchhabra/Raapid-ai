"""PHI detection, the human checkpoint, and session memory."""

from __future__ import annotations

import pytest

from app.guardrails.phi import PhiDetector
from app.memory.session_store import SessionStore, Turn, thread_id
from tests.fakes import done, grounded_draft, tool_call

MESSAGE = "Potassium for Maria Synthetic-Alvarez, MRN SYN-100231, DOB 03/14/1956?"
SEARCH = tool_call("search_documents", {"query": "potassium lab results"})


@pytest.fixture(scope="module")
def detector():
    from app.config import Settings

    return PhiDetector(Settings(_env_file=None))


def test_detects_and_redacts_synthetic_identifiers(detector):
    assert set(detector.entity_types(MESSAGE)) == {"PERSON", "MRN", "DATE_OF_BIRTH"}
    redacted = detector.redact(MESSAGE)
    assert "SYN-100231" not in redacted and "Alvarez" not in redacted and "1956" not in redacted
    assert "<MRN>" in redacted


@pytest.mark.parametrize("text", ["Patient Linda Mockwell has TSH 2.1", "Labs for Linda Mockwell (MRN SYN-100912)"])
def test_names_next_to_clinical_cues_are_detected(detector, text):
    assert "PERSON" in detector.entity_types(text)


@pytest.mark.parametrize("text", ["MY NAME IS RONAK", "my name is ronak", "My name is Ronak Chhabra"])
def test_stated_names_are_detected_in_any_case(detector, text):
    redacted = detector.redact(text)
    assert "ronak" not in redacted.lower() and "chhabra" not in redacted.lower()


@pytest.mark.parametrize(
    "text",
    [
        "What is the combined mock coefficient for E11.22, E11.42 and N18.4?",
        "What was the top documentation gap in the Q3 2026 audit?",
        "The visit on 2026-10-08 was within 6 months.",
    ],
)
def test_codes_and_visit_dates_are_not_phi(detector, text):
    assert detector.detect(text) == []


@pytest.mark.parametrize("decision,action", [("redact", "redacted"), ("proceed", "proceeded")])
async def test_interrupt_then_resume(services, chat, decision, action):
    paused = await services.runner.run("t-phi", MESSAGE, phi_policy="review")
    assert paused.review["type"] == "phi_review" and not chat.calls  # nothing reached the model
    assert "SYN-100231" not in paused.review["redacted_preview"]
    chat.script = [SEARCH, done(), grounded_draft()]
    outcome = await services.runner.resume("t-phi", decision)
    assert outcome.answer.phi.action == action
    # What the user typed, as sent to the model. (Retrieved documents may themselves contain identifiers.)
    question = str(chat.calls[0]["messages"][1].content)
    assert ("SYN-100231" in question) == (decision == "proceed")
    assert ("PHI was sent to the model on the user's decision" in outcome.answer.review_reasons) == (
        decision == "proceed"
    )


@pytest.mark.parametrize("decision", ["cancel", "something-else"])
async def test_cancel_or_unknown_decision_sends_nothing(services, chat, decision):
    await services.runner.run("t-phi", MESSAGE, phi_policy="review")
    outcome = await services.runner.resume("t-phi", decision)
    assert outcome.answer.status == "cancelled" and not chat.calls and outcome.effective_message == ""


async def test_auto_redact_does_not_pause(services, chat):
    chat.script = [SEARCH, done(), grounded_draft()]
    outcome = await services.runner.run("t-auto", MESSAGE, phi_policy="auto_redact")
    assert outcome.answer.phi.action == "redacted" and "<MRN>" in outcome.effective_message


async def test_follow_up_uses_history(services, chat):
    history = [{"user": "What changed at the visit?", "assistant": "Glipizide was stopped.", "documents": []}]
    chat.script = ['{"standalone_query": "Why was glipizide stopped?"}', SEARCH, done(), grounded_draft()]
    await services.runner.run("t-follow", "Why was it stopped?", history=history, phi_policy="allow")
    assert chat.calls[1]["messages"][1].content == "Why was glipizide stopped?"


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


def store(settings, deleted, summarizer=None, clock=None):
    async def summarize(summary, turn):
        return f"{summary} {turn.user}".strip()

    return SessionStore(settings, summarizer or summarize, deleted.append, clock or Clock())


async def test_window_keeps_recent_turns_and_folds_older_ones(offline_settings):
    memory = store(offline_settings, [])
    session = await memory.create()
    for i in range(10):
        await memory.append(session.session_id, Turn(f"q{i}", f"a{i}"))
    assert [t.user for t in session.turns] == [f"q{i}" for i in range(4, 10)]
    assert session.summary == "q0 q1 q2 q3"


async def test_summary_is_capped_and_survives_a_failing_summarizer(offline_settings):
    async def failing(summary, turn):
        raise RuntimeError("down")

    settings = offline_settings.model_copy(update={"memory_window_turns": 1, "memory_summary_max_tokens": 20})
    memory = store(settings, [], summarizer=failing)
    session = await memory.create()
    for i in range(8):
        await memory.append(session.session_id, Turn(f"question number {i}", "a"))
    from app.ingestion.chunking import count_tokens

    assert session.summary and count_tokens(session.summary) <= 20


async def test_ttl_sweep_and_delete_remove_pending_checkpoints(offline_settings):
    deleted, clock = [], Clock()
    memory = store(offline_settings, deleted, clock=clock)
    old, fresh = await memory.create(), await memory.create()
    old.pending["turn1"] = "hybrid_rerank"
    clock.now = offline_settings.session_ttl_minutes * 60 + 1
    await memory.get(fresh.session_id)  # touching a session keeps it alive
    assert await memory.sweep() == 1
    assert await memory.get(old.session_id) is None and deleted == [thread_id(old.session_id, "turn1")]
    assert await memory.delete(fresh.session_id) and not await memory.delete(fresh.session_id)
