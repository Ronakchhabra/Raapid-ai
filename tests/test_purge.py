"""Purge removes every copy of ingested content and leaves the model files. Runs in a temporary folder."""

import sys
from unittest.mock import MagicMock

from app.config import REPO_ROOT
from tests.conftest import make_settings

sys.path.insert(0, str(REPO_ROOT / "scripts"))

import purge  # noqa: E402


def filled(tmp_path, **overrides):
    settings = make_settings(tmp_path, **overrides)
    uploads = settings.data_path / "uploads"
    folders = [uploads, settings.media_path, settings.cache_path, settings.qdrant_dir]
    for folder in folders:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "x").write_text("x")
    files = [settings.tables_path, settings.registry_path]
    for file in files:
        file.write_text("x")
    keep = settings.data_path / "models"
    keep.mkdir(exist_ok=True)
    return settings, folders + files, keep


def test_local_content_is_removed_and_models_are_kept(tmp_path):
    settings, content, keep = filled(tmp_path)
    purge.main(settings)
    assert not any(path.exists() for path in content) and keep.exists()


def test_a_server_collection_is_deleted_too(tmp_path, monkeypatch):
    client = MagicMock()
    monkeypatch.setattr(purge, "QdrantClient", lambda **kwargs: client)
    settings, _, _ = filled(tmp_path, qdrant_url="http://localhost:6333")
    purge.main(settings)
    client.delete_collection.assert_called_once_with(settings.qdrant_collection)
