"""P0 smoke tests: config, health without a key, sample corpus and golden set."""

from __future__ import annotations

import json
import logging

import pytest
from fastapi.testclient import TestClient

from app.config import REPO_ROOT, Settings
from app.llm import gemini
from app.logging import JsonFormatter
from app.main import create_app


def test_config_loads_without_key(offline_settings: Settings):
    assert not offline_settings.has_api_key
    assert offline_settings.embed_dim == 768
    with pytest.raises(gemini.MissingApiKeyError):
        gemini.genai_client(offline_settings)


def test_env_example_parses_and_has_empty_key():
    settings = Settings(_env_file=REPO_ROOT / ".env.example")
    assert settings.price_chat_in is None
    assert settings.qdrant_url == ""
    assert "GEMINI_API_KEY=\n" in (REPO_ROOT / ".env.example").read_text(encoding="utf-8")


def test_relative_paths_resolve_from_repo_root(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    assert Settings(_env_file=None).data_path == (REPO_ROOT / "data").resolve()


def test_health_without_key(offline_settings: Settings):
    with TestClient(create_app(offline_settings)) as client:
        response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["gemini"] == "missing_key"
    assert response.headers["x-trace-id"]


def test_sample_corpus_present():
    files = sorted(p.name for p in (REPO_ROOT / "sample_docs").iterdir() if p.is_file())
    assert [f[:3] for f in files] == [f"0{i}_" for i in range(1, 8)]


def test_golden_set_parses():
    items = json.loads((REPO_ROOT / "evals" / "golden_set.json").read_text(encoding="utf-8"))["items"]
    assert len(items) == 14
    assert sum(item["core"] for item in items) == 10


def test_log_formatter_drops_content_by_default():
    record = logging.makeLogRecord({"msg": "chat turn", "query": "secret question", "chunks": 3})
    safe = JsonFormatter(log_content=False).format(record)
    assert "secret question" not in safe and '"chunks": 3' in safe
    assert "secret question" in JsonFormatter(log_content=True).format(record)


class _ApiError(Exception):
    def __init__(self, code: int) -> None:
        self.code = code


def test_retry_then_success_on_429():
    attempts = []

    def flaky():
        attempts.append(1)
        if len(attempts) < 3:
            raise _ApiError(429)
        return "ok"

    assert gemini.call(flaky, wait_min=0, wait_max=0) == "ok"
    assert len(attempts) == 3


def test_persistent_5xx_becomes_unavailable():
    def down():
        raise _ApiError(503)

    with pytest.raises(gemini.GeminiUnavailableError) as info:
        gemini.call(down, wait_min=0, wait_max=0)
    assert info.value.status == 503 and info.value.retry_after > 0


def test_client_error_is_not_retried():
    attempts = []

    def bad_request():
        attempts.append(1)
        raise _ApiError(400)

    with pytest.raises(_ApiError):
        gemini.call(bad_request, wait_min=0, wait_max=0)
    assert len(attempts) == 1


def test_usage_cost(offline_settings: Settings):
    tracker = gemini.start_usage_tracking()
    gemini.record_usage(offline_settings.gemini_chat_model, 1_000_000, 0)
    assert tracker.cost_usd(offline_settings) is None  # price not configured
    priced = offline_settings.model_copy(update={"price_chat_in": 2.0, "price_chat_out": 4.0})
    assert tracker.cost_usd(priced) == pytest.approx(2.0)
