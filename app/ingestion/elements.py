"""The common element model every loader emits (spec 6.1)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class ElementType(StrEnum):
    HEADING = "heading"
    TEXT = "text"
    TABLE = "table"
    IMAGE = "image"
    OCR_TEXT = "ocr"
    NOTES = "notes"


@dataclass
class Element:
    type: ElementType
    text: str  # markdown for tables, caption for images, OCR markdown for scans
    doc_id: str
    doc_name: str
    file_type: str
    page: int | None = None  # PDF page or PPTX slide number
    sheet: str | None = None
    section_path: list[str] = field(default_factory=list)
    image_path: str | None = None  # relative to the media folder
    meta: dict = field(default_factory=dict)


@dataclass
class ImageAsset:
    """Raw image bytes found by a loader; saved and captioned later."""

    data: bytes
    context: str  # nearby text, passed to the captioner
    page: int | None = None
    sheet: str | None = None
    section_path: list[str] = field(default_factory=list)


@dataclass
class OcrPage:
    """A rendered page that has to be read by vision OCR."""

    page: int
    png: bytes
    section_path: list[str] = field(default_factory=list)


@dataclass
class LoadedDocument:
    elements: list[Element] = field(default_factory=list)
    images: list[ImageAsset] = field(default_factory=list)
    ocr_pages: list[OcrPage] = field(default_factory=list)
