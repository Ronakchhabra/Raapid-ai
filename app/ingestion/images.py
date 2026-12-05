"""Figures: filter, deduplicate, save under data/media and caption them."""

from __future__ import annotations

import hashlib
import io
from typing import Literal

from PIL import Image
from pydantic import BaseModel

from app.config import Settings
from app.ingestion.elements import Element, ElementType, ImageAsset
from app.ingestion.vision import Vision, cached_map
from app.skills import load_skill

MIN_IMAGE_SIDE = 120


class CaptionResult(BaseModel):
    summary: str
    figure_type: Literal["chart", "diagram", "photo", "scan", "table_image", "other"] = "other"
    visible_text: str = ""
    key_values: list[str] = []

    def chunk_text(self) -> str:
        parts = [self.summary, self.visible_text, "; ".join(self.key_values)]
        return "\n".join(p.strip() for p in parts if p.strip())


def to_png(data: bytes) -> bytes | None:
    """Normalise to PNG; None for unreadable or small (decorative) images."""
    try:
        with Image.open(io.BytesIO(data)) as image:
            if min(image.size) < MIN_IMAGE_SIDE:
                return None
            out = io.BytesIO()
            image.convert("RGB").save(out, format="PNG")
            return out.getvalue()
    except (OSError, ValueError, Image.DecompressionBombError):
        return None


def caption_images(
    assets: list[ImageAsset], doc_id: str, doc_name: str, file_type: str, vision: Vision, settings: Settings
) -> tuple[list[Element], list[str]]:
    unique: dict[str, tuple[ImageAsset, bytes]] = {}
    for asset in assets:
        if png := to_png(asset.data):
            unique.setdefault(hashlib.sha256(png).hexdigest()[:16], (asset, png))
    if not unique:
        return [], []

    folder = settings.media_path / doc_id
    folder.mkdir(parents=True, exist_ok=True)
    items = []
    instructions = load_skill("describe-figure").instructions
    for digest, (asset, png) in unique.items():
        (folder / f"{digest}.png").write_bytes(png)
        section = " > ".join(asset.section_path)
        items.append(
            (
                png,
                f"{instructions}\nDocument: {doc_name}\nSection: {section}\n{asset.context}",
            )
        )
    results = cached_map("caption", items, settings.gemini_vision_model, CaptionResult, vision, settings)

    elements, warnings = [], []
    for (digest, (asset, _)), result in zip(unique.items(), results, strict=True):
        if isinstance(result, Exception):
            warnings.append(f"image {digest}: caption_failed ({type(result).__name__})")
            continue
        elements.append(
            Element(
                ElementType.IMAGE,
                result.chunk_text(),
                doc_id,
                doc_name,
                file_type,
                page=asset.page,
                sheet=asset.sheet,
                section_path=asset.section_path,
                image_path=f"{doc_id}/{digest}.png",
                meta={"figure_type": result.figure_type},
            )
        )
    return elements, warnings
