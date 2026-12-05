"""Copy the locally ingested corpus into `deploy/seed`, so the container starts with it already indexed.

Stop the API first. The sample corpus is synthetic; do not run this over a store that holds anything else.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402

SEED = ROOT / "deploy" / "seed"
PARTS = ("media", "uploads", "cache", "registry.json")


def main() -> int:
    settings = get_settings()
    data, qdrant = settings.data_path, Path(settings.qdrant_path)
    registry = data / "registry.json"
    if not registry.exists() or not (qdrant / "meta.json").exists():
        raise SystemExit("No ingested corpus found. Run `make ingest` or start the app once first.")
    samples = {p.name for p in (ROOT / "sample_docs").glob("*.*")}
    names = {record["name"] for record in json.loads(registry.read_text(encoding="utf-8")).values()}
    if extra := sorted(names - samples):
        raise SystemExit(f"The store holds documents that are not synthetic samples: {', '.join(extra)}")
    shutil.rmtree(SEED, ignore_errors=True)
    SEED.mkdir(parents=True)
    (SEED / ".gitkeep").touch()
    for part in PARTS:
        source = data / part
        if source.is_dir():
            shutil.copytree(source, SEED / part)
        elif source.is_file():
            shutil.copy2(source, SEED / part)
    shutil.copytree(qdrant, SEED / "qdrant", ignore=shutil.ignore_patterns(".lock"))
    print(f"seeded {len(names)} documents into {SEED}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
