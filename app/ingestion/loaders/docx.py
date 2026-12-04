"""DOCX loader: paragraphs and tables in body order, heading trail, inline images with captions."""

from __future__ import annotations

import io
import re

from docx import Document
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph

from app.config import Settings
from app.ingestion.elements import Element, ElementType, ImageAsset, LoadedDocument
from app.ingestion.loaders.common import markdown_table, push_heading


def load(data: bytes, doc_id: str, doc_name: str, file_type: str, settings: Settings) -> LoadedDocument:
    document = Document(io.BytesIO(data))
    result = LoadedDocument()
    path: list[str] = []
    levels: list[int] = []
    pending: ImageAsset | None = None  # an image waiting for the caption paragraph that follows it
    list_number = 0

    def add(kind: ElementType, text: str) -> None:
        result.elements.append(Element(kind, text, doc_id, doc_name, file_type, section_path=list(path)))

    for child in document.element.body.iterchildren():
        if child.tag == qn("w:tbl"):
            rows = [[cell.text for cell in row.cells] for row in Table(child, document).rows]
            if markdown := markdown_table(rows):
                add(ElementType.TABLE, markdown)
            continue
        if child.tag != qn("w:p"):
            continue
        paragraph = Paragraph(child, document)
        text = paragraph.text.strip()
        style = paragraph.style.name if paragraph.style is not None else ""
        if match := re.match(r"(?:Heading (\d)|Title)$", style):
            if text:
                push_heading(path, levels, text, level=int(match.group(1) or 0))
                add(ElementType.HEADING, text)
            continue
        for blip in child.iter(qn("a:blip")):
            if relation := blip.get(qn("r:embed")):
                before = " ".join(e.text for e in result.elements[-2:])[:600]
                pending = ImageAsset(document.part.related_parts[relation].blob, before, section_path=list(path))
                result.images.append(pending)
        if not text:
            continue
        if pending is not None:
            if text.lower().startswith("figure"):
                pending.context = f"Caption: {text}\n{pending.context}"
            pending = None
        list_number = list_number + 1 if style.startswith("List Number") else 0
        add(ElementType.TEXT, f"{list_number}. {text}" if list_number else text)
    return result
