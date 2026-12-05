"""CSV loader: header-detected tables in row groups, like an XLSX sheet."""

from __future__ import annotations

from app.config import Settings
from app.ingestion.elements import Element, ElementType, LoadedDocument
from app.ingestion.loaders.common import markdown_table
from app.tables.reader import blocks, csv_rows


def load(data: bytes, doc_id: str, doc_name: str, file_type: str, settings: Settings) -> LoadedDocument:
    result = LoadedDocument()
    size = settings.xlsx_rows_per_chunk
    for block in blocks(csv_rows(data)):
        header, body = block[0], block[1:]
        if not body:
            result.elements.append(Element(ElementType.TEXT, " ".join(header), doc_id, doc_name, file_type))
        for start in range(0, len(body), size):
            text = markdown_table([header, *body[start : start + size]])
            result.elements.append(Element(ElementType.TABLE, text, doc_id, doc_name, file_type))
    return result
