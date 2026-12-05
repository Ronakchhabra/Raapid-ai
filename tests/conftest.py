from __future__ import annotations

import shutil

import pytest
from fastapi.testclient import TestClient

from app.config import REPO_ROOT, Settings, get_settings
from app.main import create_app
from app.services import Services, build_services
from tests.fakes import FakeChatModel, FakeDenseEmbedder, FakeReranker, FakeVision, fake_sentence_embedder

SAMPLES = REPO_ROOT / "sample_docs"
# Reuse already-downloaded local models (BM25 is real in tests); nothing else is read from the real .env.
MODEL_CACHE = str(get_settings().model_cache_path)


def make_settings(root, **overrides) -> Settings:
    values = {
        "data_dir": str(root / "data"),
        "qdrant_path": str(root / "data" / "qdrant"),
        "model_cache_dir": MODEL_CACHE,
        "auto_ingest_samples": False,
        "gemini_api_key": "",
    }
    return Settings(_env_file=None, **{**values, **overrides})


def make_services(settings: Settings, chat: FakeChatModel, vision: FakeVision) -> Services:
    return build_services(
        settings,
        llm=lambda light: (chat, "fake-light" if light else "fake-chat"),
        dense=FakeDenseEmbedder(settings.embed_dim),
        reranker=FakeReranker(),
        sentences=fake_sentence_embedder,
        vision=vision,
    )


@pytest.fixture(autouse=True)
def _no_real_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)


@pytest.fixture
def offline_settings(tmp_path) -> Settings:
    return make_settings(tmp_path)


@pytest.fixture(scope="session")
def corpus_dir(tmp_path_factory):
    """All seven sample documents, ingested once with fake Gemini calls; tests work on a copy."""
    root = tmp_path_factory.mktemp("corpus")
    services = make_services(make_settings(root), FakeChatModel(), FakeVision())
    for path in sorted(SAMPLES.glob("*.*")):
        record = services.pipeline.ingest_path(path)
        assert record.status == "ready", f"{path.name}: {record.status} {record.error} {record.warnings}"
    services.store.close()
    return root


@pytest.fixture
def chat() -> FakeChatModel:
    return FakeChatModel()


@pytest.fixture
def vision() -> FakeVision:
    return FakeVision()


@pytest.fixture
def services(corpus_dir, tmp_path, chat, vision):
    shutil.copytree(corpus_dir / "data", tmp_path / "data", ignore=shutil.ignore_patterns(".lock"))
    built = make_services(make_settings(tmp_path), chat, vision)
    yield built
    built.store.close()


@pytest.fixture
def empty_services(tmp_path, chat, vision):
    built = make_services(make_settings(tmp_path), chat, vision)
    yield built
    built.store.close()


@pytest.fixture
def client(services):
    with TestClient(create_app(services=services)) as test_client:
        yield test_client
