"""XLSX loader: one section per sheet, header-detected tables in row groups, images and native charts."""

from __future__ import annotations

import io
import re
import zipfile
from xml.etree import ElementTree

from openpyxl import load_workbook

from app.config import Settings
from app.ingestion.elements import Element, ElementType, ImageAsset, LoadedDocument
from app.ingestion.loaders.common import markdown_table

_DRAWING_TEXT = "{http://schemas.openxmlformats.org/drawingml/2006/main}t"
_CHART_REF = "{http://schemas.openxmlformats.org/drawingml/2006/chart}f"


def _blocks(rows: list[tuple]) -> list[list[list[object]]]:
    """Split a sheet into blocks separated by empty rows."""
    blocks: list[list[list[object]]] = [[]]
    for row in rows:
        values = list(row)
        while values and values[-1] is None:
            values.pop()
        if values:
            blocks[-1].append(values)
        elif blocks[-1]:
            blocks.append([])
    return [b for b in blocks if b]


def _chart_descriptions(data: bytes) -> list[tuple[str, str]]:
    """(sheet, description) for each native chart. openpyxl drops charts on load, so read the XML."""
    found = []
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for name in sorted(n for n in archive.namelist() if re.match(r"xl/charts/chart\d+\.xml$", n)):
            root = ElementTree.fromstring(archive.read(name))
            title = " ".join(t.text or "" for t in root.iter(_DRAWING_TEXT)).strip() or "untitled"
            refs = [f.text for f in root.iter(_CHART_REF) if f.text]
            sheet = refs[0].split("!")[0].strip("'") if refs else "charts"
            found.append((sheet, f"Native spreadsheet chart titled '{title}'. Data ranges: {', '.join(refs)}."))
    return found


def load(data: bytes, doc_id: str, doc_name: str, file_type: str, settings: Settings) -> LoadedDocument:
    workbook = load_workbook(io.BytesIO(data), data_only=True)
    result = LoadedDocument()
    size = settings.xlsx_rows_per_chunk

    def add(kind: ElementType, text: str, sheet: str) -> None:
        result.elements.append(Element(kind, text, doc_id, doc_name, file_type, sheet=sheet, section_path=[sheet]))

    for sheet in workbook.worksheets:
        columns = ""
        for block in _blocks(list(sheet.iter_rows(values_only=True))):
            if len(block) == 1:  # a lone line such as a note or footer, not a table
                add(ElementType.TEXT, " ".join(str(v) for v in block[0] if v is not None), sheet.title)
                continue
            header, body = block[0], block[1:]
            columns = columns or ", ".join(str(v) for v in header if v is not None)
            for start in range(0, len(body), size):
                add(ElementType.TABLE, markdown_table([header, *body[start : start + size]]), sheet.title)
        for image in getattr(sheet, "_images", []):
            context = f"Image on sheet '{sheet.title}'. Sheet columns: {columns}"
            result.images.append(ImageAsset(image._data(), context, sheet=sheet.title, section_path=[sheet.title]))
    for sheet_name, description in _chart_descriptions(data):
        add(ElementType.TEXT, description, sheet_name)
    return result
