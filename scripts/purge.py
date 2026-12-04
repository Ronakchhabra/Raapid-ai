"""Delete local runtime data: vectors, extracted media, OCR/caption cache and the document registry.

Downloaded model weights are kept. Stop the API first (embedded Qdrant holds a lock on its folder).
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import get_settings  # noqa: E402


def main() -> None:
    settings = get_settings()
    for target in (settings.qdrant_dir, settings.media_path, settings.cache_path):
        if target.exists():
            shutil.rmtree(target)
            print("removed", target)
    if settings.registry_path.exists():
        settings.registry_path.unlink()
        print("removed", settings.registry_path)


if __name__ == "__main__":
    main()
