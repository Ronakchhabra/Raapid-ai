"""The optional external MCP endpoint: off by default, admin only."""

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.main import create_app

HEADERS = {"accept": "application/json, text/event-stream"}
LIST = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}


def post(services, **headers):
    with TestClient(create_app(services=services), base_url="http://127.0.0.1:8000") as client:
        return client.post("/mcp", json=LIST, headers={**HEADERS, **headers})


def test_off_by_default(services):
    assert post(services).status_code == 404


def test_an_external_client_can_list_the_tools(services):
    services.settings.mcp_http = True
    names = [t["name"] for t in post(services).json()["result"]["tools"]]
    assert "search_documents" in names and "general_knowledge" not in names


@pytest.mark.parametrize("code,status", [("", 403), ("view", 403), ("admin", 200)])
def test_only_an_admin_may_use_it(services, code, status):
    services.settings.mcp_http = True
    services.settings = services.settings.model_copy(
        update={"access_code": SecretStr("view"), "admin_code": SecretStr("admin")}
    )
    assert post(services, **({"x-access-code": code} if code else {})).status_code == status
