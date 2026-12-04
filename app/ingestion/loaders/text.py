"""TXT and Markdown loader: markdown headings become sections and tables stay whole."""

from __future__ import annotations

import re

from app.config import Settings
from app.ingestion.elements import Element, ElementType, LoadedDocument
from app.ingestion.loaders.common import push_heading


def load(data: bytes, doc_id: str, doc_name: str, file_type: str, settings: Settings) -> LoadedDocument:
    result = LoadedDocument()
    path: list[str] = []
    levels: list[int] = []
    buffer: list[str] = []
    in_table = False

    def add(kind: ElementType, text: str) -> None:
        result.elements.append(Element(kind, text, doc_id, doc_name, file_type, section_path=list(path)))

    def flush() -> None:
        if text := "\n".join(buffer).strip():
            add(ElementType.TABLE if in_table else ElementType.TEXT, text)
        buffer.clear()

    for line in data.decode("utf-8-sig").splitlines():
        heading = re.match(r"(#{1,6})\s+(.*)", line) if file_type == "md" else None
        is_table = line.lstrip().startswith("|")
        if heading or is_table != in_table or not line.strip():
            flush()
            in_table = is_table
        if heading:
            push_heading(path, levels, heading.group(2).strip(), len(heading.group(1)))
            add(ElementType.HEADING, path[-1])
        elif line.strip():
            buffer.append(line)
    flush()
    return result
