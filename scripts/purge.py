"""Delete runtime data: vectors, uploaded files, SQL tables, extracted media, OCR/caption cache and the registry.

With QDRANT_URL set, the configured collection on that server is deleted too. Downloaded model weights are kept.
Stop the API first (embedded Qdrant holds a lock on its folder).
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from qdrant_client import QdrantClient  # noqa: E402

from app.config import Settings, get_settings  # noqa: E402


def main(settings: Settings | None = None) -> None:
    settings = settings or get_settings()
    if url := settings.qdrant_url.strip():
        client = QdrantClient(url=url)
        if client.delete_collection(settings.qdrant_collection):
            print("removed collection", settings.qdrant_collection)
        client.close()
    uploads = settings.data_path / "uploads"
    for target in (settings.qdrant_dir, uploads, settings.media_path, settings.cache_path):
        if target.exists():
            shutil.rmtree(target)
            print("removed", target)
    for target in (settings.tables_path, settings.registry_path):
        if target.exists():
            target.unlink()
            print("removed", target)


if __name__ == "__main__":
    main()
