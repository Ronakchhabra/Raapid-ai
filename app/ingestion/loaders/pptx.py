"""PPTX loader: per slide title, text frames, tables, pictures and speaker notes."""

from __future__ import annotations

import io

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from app.config import Settings
from app.ingestion.elements import Element, ElementType, ImageAsset, LoadedDocument
from app.ingestion.loaders import FileTooLargeError
from app.ingestion.loaders.common import markdown_table


def load(data: bytes, doc_id: str, doc_name: str, file_type: str, settings: Settings) -> LoadedDocument:
    presentation = Presentation(io.BytesIO(data))
    if len(presentation.slides) > settings.max_pages:
        raise FileTooLargeError(f"Deck has {len(presentation.slides)} slides; the limit is {settings.max_pages}.")
    result = LoadedDocument()
    for number, slide in enumerate(presentation.slides, start=1):
        title_shape = slide.shapes.title
        title = title_shape.text.strip() if title_shape is not None else ""
        path = [title or f"Slide {number}"]
        parts: list[tuple[ElementType, str]] = [(ElementType.HEADING, title)] if title else []
        texts: list[str] = []
        pictures: list[bytes] = []
        for shape in slide.shapes:
            if title_shape is not None and shape.shape_id == title_shape.shape_id:
                continue
            if shape.has_table:
                if markdown := markdown_table([[c.text for c in row.cells] for row in shape.table.rows]):
                    parts.append((ElementType.TABLE, markdown))
            elif shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                pictures.append(shape.image.blob)
            elif shape.has_text_frame and shape.text_frame.text.strip():
                texts.append(shape.text_frame.text.strip())
        if texts:
            parts.append((ElementType.TEXT, "\n".join(texts)))
        notes = slide.notes_slide.notes_text_frame.text.strip() if slide.has_notes_slide else ""
        if notes:
            parts.append((ElementType.NOTES, f"Speaker notes: {notes}"))
        result.elements += [
            Element(kind, text, doc_id, doc_name, file_type, page=number, section_path=list(path))
            for kind, text in parts
        ]
        context = f"Slide {number}: {title}\n{' '.join(texts)}\n{notes}"[:600]
        result.images += [ImageAsset(blob, context, page=number, section_path=list(path)) for blob in pictures]
    return result
