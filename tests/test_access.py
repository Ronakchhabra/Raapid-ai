"""Roles, the access codes that grant them, the question limit and read-only mode."""

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.main import create_app
from tests.fakes import done, grounded_draft, tool_call

SEARCH = tool_call("search_documents", {"query": "CGM coverage criteria"})
VIEWER, EDITOR, ADMIN = ({"x-access-code": c} for c in ("look only", "can add", "can remove"))
NOTE = {"files": ("note.md", b"# Synthetic note\n\nThe fictional widget value is 12.")}


def app_with(services, **settings):
    services.settings = services.settings.model_copy(update=settings)
    return TestClient(create_app(services=services))


CODES = {
    "access_code": SecretStr("look only"),
    "editor_code": SecretStr("can add"),
    "admin_code": SecretStr("can remove"),
}


@pytest.fixture
def protected(services):
    with app_with(services, **CODES) as client:
        yield client


def test_everything_but_health_needs_a_code(protected):
    assert protected.get("/api/health").status_code == 200
    assert protected.get("/api/documents").status_code == 401
    assert protected.get("/api/me", headers={"x-access-code": "wrong"}).status_code == 401
    protected.cookies.set("access_code", "look%20only")  # what the browser sends, including for images
    assert protected.get("/api/documents").status_code == 200


@pytest.mark.parametrize(
    "headers,role,allowed",
    [(VIEWER, "viewer", ["ask"]), (EDITOR, "editor", ["ask", "upload"]), (ADMIN, "admin", ["ask", "upload", "delete"])],
)
def test_each_code_grants_its_role(protected, headers, role, allowed):
    me = protected.get("/api/me", headers=headers).json()
    assert (me["role"], me["permissions"], me["sign_in_required"]) == (role, allowed, True)


def test_upload_and_delete_follow_the_role(protected):
    assert protected.post("/api/documents", files=NOTE, headers=VIEWER).status_code == 403
    uploaded = protected.post("/api/documents", files=NOTE, headers=EDITOR)
    assert uploaded.status_code == 202
    doc_id = uploaded.json()[0]["doc_id"]
    assert protected.delete(f"/api/documents/{doc_id}", headers=VIEWER).status_code == 403
    assert protected.delete(f"/api/documents/{doc_id}", headers=EDITOR).status_code == 403
    assert protected.delete(f"/api/documents/{doc_id}", headers=ADMIN).status_code == 204


def test_without_codes_local_use_is_admin(client):
    me = client.get("/api/me").json()
    assert me["role"] == "admin" and not me["sign_in_required"]


def test_read_only_removes_document_changes_even_from_admin(services):
    with app_with(services, **CODES, read_only=True) as client:
        assert client.post("/api/documents", files=NOTE, headers=ADMIN).status_code == 403
        assert client.get("/api/me", headers=ADMIN).json()["permissions"] == ["ask"]


def test_questions_are_limited_per_hour(services, chat):
    chat.script = [SEARCH, done(), grounded_draft()]
    body = {"query": "What are the CGM coverage criteria?"}
    with app_with(services, rate_limit_per_hour=1) as client:
        assert client.post("/api/query", json=body).status_code == 200
        refused = client.post("/api/query", json=body)
    assert refused.status_code == 429 and int(refused.headers["retry-after"]) > 0
