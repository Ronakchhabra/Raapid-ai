"""The streaming chat endpoints: progress first, one verified result last."""

import json

from langchain_core.messages import AIMessage

from app.llm import progress
from tests.fakes import done, grounded_draft, tool_call
from tests.test_api import ServerDown

SEARCH = tool_call("search_documents", {"query": "CGM coverage criteria"})


def lines(response) -> list[dict]:
    return [json.loads(line) for line in response.text.splitlines()]


def new_session(client) -> str:
    return client.post("/api/session").json()["session_id"]


def test_steps_stream_before_the_single_result(client, chat):
    chat.script = [SEARCH, done(), grounded_draft()]
    body = {"session_id": new_session(client), "message": "What are the CGM coverage criteria?"}
    response = client.post("/api/chat/stream", json=body)
    events = lines(response)
    assert response.headers["content-type"].startswith("application/x-ndjson")
    assert [e["type"] for e in events].count("result") == 1 and events[-1]["type"] == "result"
    assert events[-1]["data"]["status"] == "answered"
    steps = [e["text"] for e in events if e["type"] == "step"]
    assert "Searching the documents: CGM coverage criteria" in steps
    assert steps.index("Writing an answer from the retrieved sources") < steps.index(
        "Checking every citation and quote"
    )


def test_phi_review_pauses_and_resumes_over_the_stream(client, chat):
    session = new_session(client)
    body = {"session_id": session, "message": "Potassium for MRN SYN-100487?"}
    paused = lines(client.post("/api/chat/stream", json=body))[-1]["data"]
    assert paused["status"] == "interrupt" and not chat.calls  # nothing reached the model
    chat.script = [SEARCH, done(), grounded_draft()]
    decision = {"session_id": session, "turn_id": paused["turn_id"], "decision": "redact"}
    events = lines(client.post("/api/chat/resume/stream", json=decision))
    assert events[-1]["data"]["status"] == "answered"
    assert "SYN-100487" not in json.dumps(events)  # redacted before any step is shown
    assert client.post("/api/chat/resume/stream", json=decision).status_code == 409


def test_failures_end_the_stream_with_an_error_line(client, chat, monkeypatch):
    monkeypatch.setattr("app.llm.gemini.RETRY_ATTEMPTS", 1)
    chat.script = [ServerDown()]
    body = {"session_id": new_session(client), "message": "CGM criteria?"}
    last = lines(client.post("/api/chat/stream", json=body))[-1]
    assert last["type"] == "error" and last["status"] == 503


def test_unknown_session_is_a_plain_404(client):
    assert client.post("/api/chat/stream", json={"session_id": "nope", "message": "hi"}).status_code == 404


def test_only_thought_blocks_are_forwarded():
    content = [{"type": "thinking", "thinking": "Compare the criteria."}, {"type": "text", "text": "secret draft"}]
    assert progress.thought_texts(content) == ["Compare the criteria."]
    assert progress.thought_texts(AIMessage(content="plain").content) == []
    assert progress.model_config() is None  # nobody listening: models are called exactly as before
