"""Vision OCR for scanned and handwritten pages, cached by image hash."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from app.config import Settings
from app.ingestion.elements import Element, ElementType, OcrPage
from app.ingestion.vision import Vision, cached_map
from app.skills import load_skill


class OcrResult(BaseModel):
    markdown: str
    illegible_count: int = 0
    handwriting: bool = False
    confidence: Literal["low", "medium", "high"] = "medium"


def ocr_pages(
    pages: list[OcrPage], doc_id: str, doc_name: str, file_type: str, vision: Vision, settings: Settings
) -> tuple[list[Element], list[str]]:
    prompt = load_skill("transcribe-page").instructions
    results = cached_map(
        "ocr", [(page.png, prompt) for page in pages], settings.gemini_ocr_model, OcrResult, vision, settings
    )
    elements, warnings = [], []
    for page, result in zip(pages, results, strict=True):
        if isinstance(result, Exception) or not result.markdown.strip():
            reason = type(result).__name__ if isinstance(result, Exception) else "empty output"
            warnings.append(f"page {page.page}: ocr_failed ({reason})")
            continue
        # Illegible words make the page low confidence whatever the model reported.
        confidence = "low" if result.illegible_count > 2 else result.confidence
        meta = {"ocr_confidence": confidence, "handwriting": result.handwriting}
        elements.append(
            Element(
                ElementType.OCR_TEXT,
                result.markdown.strip(),
                doc_id,
                doc_name,
                file_type,
                page=page.page,
                section_path=page.section_path,
                meta=meta,
            )
        )
    return elements, warnings
