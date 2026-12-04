from __future__ import annotations

import pytest

from app.config import Settings


@pytest.fixture
def offline_settings(tmp_path, monkeypatch) -> Settings:
    """Settings that ignore any real .env, have no API key and write only under tmp_path."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    return Settings(
        _env_file=None,
        data_dir=str(tmp_path / "data"),
        qdrant_path=str(tmp_path / "data" / "qdrant"),
        auto_ingest_samples=False,
    )
