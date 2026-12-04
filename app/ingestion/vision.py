"""Cached, concurrent calls to the vision model (used for both OCR and captions)."""

from __future__ import annotations

import contextvars
import hashlib
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from pydantic import BaseModel

from app.config import Settings

# (model, prompt, png, schema) -> parsed result
Vision = Callable[[str, str, bytes, type[BaseModel]], BaseModel]


def cached_map(
    kind: str,
    items: list[tuple[bytes, str]],
    model: str,
    schema: type[BaseModel],
    vision: Vision,
    settings: Settings,
) -> list[BaseModel | Exception]:
    """Run `vision` over (png, prompt) items. Results are cached by the SHA-256 of the image bytes.

    A failure is returned in place, so one bad page does not lose the whole document.
    """
    settings.cache_path.mkdir(parents=True, exist_ok=True)

    def one(item: tuple[bytes, str]) -> BaseModel | Exception:
        png, prompt = item
        path = settings.cache_path / f"{kind}_{hashlib.sha256(png).hexdigest()}.json"
        if path.exists():
            return schema.model_validate_json(path.read_text(encoding="utf-8"))
        try:
            result = vision(model, prompt, png, schema)
        except Exception as exc:  # noqa: BLE001 - reported per item by the caller
            return exc
        path.write_text(result.model_dump_json(), encoding="utf-8")
        return result

    with ThreadPoolExecutor(max_workers=settings.gemini_max_concurrency) as pool:
        # copy_context keeps usage tracking and the trace id inside the worker threads
        futures = [pool.submit(contextvars.copy_context().run, one, item) for item in items]
        return [f.result() for f in futures]
