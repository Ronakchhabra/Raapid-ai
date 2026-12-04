"""HTTP contract: status codes, the query endpoint and the chat interrupt round trip."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.fakes import done, grounded_draft, tool_call

SEARCH = tool_call("search_documents", {"query": "CGM coverage criteria"})


@pytest.fixture
def client(services):
    with TestClient(create_app(services=services)) as test_client:
        yield test_client


def test_health_reports_store_without_key(client):
    body = client.get("/api/health").json()
    assert body["gemini"] == "missing_key" and body["qdrant"] == "ok" and body["docs"] == 7


def test_query_returns_a_grounded_answer(client, chat):
    chat.script = [SEARCH, done(), grounded_draft()]
    response = client.post("/api/query", json={"query": "CGM coverage criteria?"})
    body = response.json()
    assert response.status_code == 200 and body["status"] == "answered" and body["citations"]
    assert body["meta"]["trace_id"] == response.headers["x-trace-id"]


def test_query_input_is_validated(client):
    assert client.post("/api/query", json={"query": ""}).status_code == 422
    assert client.post("/api/query", json={"query": "q", "retrieval_mode": "magic"}).status_code == 422


def test_chat_interrupt_resume_and_memory(client, chat, services):
    session = client.post("/api/session").json()["session_id"]
    paused = client.post("/api/chat", json={"session_id": session, "message": "Potassium for MRN SYN-100487?"}).json()
    assert paused["status"] == "interrupt" and paused["review"]["entities"][0]["type"] == "MRN"
    chat.script = [SEARCH, done(), grounded_draft()]
    decision = {"session_id": session, "turn_id": paused["turn_id"], "decision": "redact"}
    assert client.post("/api/chat/resume", json=decision).json()["status"] == "answered"
    assert client.post("/api/chat/resume", json=decision).status_code == 409  # applied only once
    chat.script = ['{"standalone_query": "CGM coverage criteria"}', SEARCH, done(), grounded_draft()]
    assert client.post("/api/chat", json={"session_id": session, "message": "And CGM?"}).status_code == 200
    history = str(chat.calls[-4]["messages"][-1].content)
    assert "<MRN>" in history and "SYN-100487" not in history  # memory holds the redacted turn
    assert client.delete(f"/api/session/{session}").status_code == 204
    assert client.post("/api/chat", json={"session_id": session, "message": "hi"}).status_code == 404


def test_end_session_beacon(client):
    session = client.post("/api/session").json()["session_id"]
    assert client.post(f"/api/session/{session}/end").status_code == 204


def test_upload_status_codes(client):
    assert client.post("/api/documents", files=[("files", ("a.exe", b"MZ\x00\x01"))]).status_code == 415
    client.app.state.services.settings.max_upload_mb = 0
    assert client.post("/api/documents", files=[("files", ("a.txt", b"hello"))]).status_code == 413


def test_upload_process_list_and_delete(client):
    note = b"# Test note\n\nThe synthetic patient takes metformin 500 mg daily."
    files = [("files", ("note.md", note)), ("files", ("bad.exe", b"MZ\x00"))]
    response = client.post("/api/documents", files=files)
    assert response.status_code == 202
    good, bad = response.json()
    assert bad["job_status"] == "failed" and bad["doc_id"] is None
    detail = client.get(f"/api/documents/{good['doc_id']}").json()
    assert detail["status"] == "ready" and detail["timings_ms"]["embedding"] >= 0
    assert len(client.get("/api/documents").json()) == 8
    assert client.delete(f"/api/documents/{good['doc_id']}").status_code == 204
    assert client.get(f"/api/documents/{good['doc_id']}").status_code == 404


def test_media_is_served_and_traversal_is_blocked(client, services):
    image = next(services.settings.media_path.rglob("*.png"))
    assert client.get(f"/api/media/{image.parent.name}/{image.name}").headers["content-type"] == "image/png"
    assert client.get("/api/media/..%2F..%2Fregistry/x.png").status_code == 404
    assert client.get(f"/api/media/{image.parent.name}/..%2F..%2Fregistry.json").status_code == 404


def test_missing_key_gives_a_helpful_503(services):
    services.requires_key = True
    with TestClient(create_app(services=services)) as client:
        response = client.post("/api/query", json={"query": "q"})
    assert response.status_code == 503 and "GEMINI_API_KEY" in response.json()["detail"]


class ServerDown(Exception):
    code = 503


def test_gemini_outage_gives_503_with_retry_after(client, chat, monkeypatch):
    monkeypatch.setattr("app.llm.gemini.RETRY_ATTEMPTS", 1)
    chat.script = [ServerDown()]
    response = client.post("/api/query", json={"query": "q"})
    assert response.status_code == 503 and response.headers["retry-after"]


def test_unexpected_errors_are_opaque(client, chat):
    chat.script = [RuntimeError("secret internals")]
    response = client.post("/api/query", json={"query": "q"})
    assert response.status_code == 500 and "secret" not in response.text and response.json()["trace_id"]
