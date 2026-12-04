"""PDF loader (PyMuPDF): text with headings, tables, figures, and routing of scanned pages to OCR."""

from __future__ import annotations

import re
from collections import Counter

import pymupdf

from app.config import Settings
from app.ingestion.elements import Element, ElementType, ImageAsset, LoadedDocument, OcrPage
from app.ingestion.loaders import FileTooLargeError
from app.ingestion.loaders.common import markdown_table, push_heading

OCR_DPI = 200
FULL_PAGE_IMAGE_RATIO = 0.5
HEADING_SIZE_RATIO = 1.12
_MARGIN = 0.08  # top and bottom band where running headers and footers live


def _normalise(line: str) -> str:
    return re.sub(r"\d+", "#", line.strip().lower())


def _lines(page: pymupdf.Page) -> list[dict]:
    out = []
    for block_no, block in enumerate(page.get_text("dict")["blocks"]):
        for line in block.get("lines", []):
            spans = [s for s in line["spans"] if s["text"].strip()]
            if not spans:
                continue
            rect = pymupdf.Rect(line["bbox"])
            in_margin = rect.y1 < page.rect.height * _MARGIN or rect.y0 > page.rect.height * (1 - _MARGIN)
            out.append(
                {
                    "text": "".join(s["text"] for s in line["spans"]).strip(),
                    "size": max(s["size"] for s in spans),
                    "rect": rect,
                    "block": block_no,
                    "margin": in_margin,
                }
            )
    return out


def _page_elements(lines: list[dict], tables: list, body_size: float, path: list[str], levels: list[int]):
    """Yield (type, text, section_path) for one page, merging text and tables back into reading order."""
    rects = [pymupdf.Rect(t.bbox) for t in tables]
    items: list[tuple[float, object, bool]] = [
        (ln["rect"].y0, ln, False)
        for ln in lines
        if not any(r.contains((ln["rect"].tl + ln["rect"].br) / 2) for r in rects)
    ]
    items += [(r.y0, t, True) for r, t in zip(rects, tables, strict=True)]
    buffer: list[str] = []
    block = None
    for _, item, is_table in sorted(items, key=lambda i: i[0]):
        is_heading = not is_table and item["size"] >= body_size * HEADING_SIZE_RATIO and len(item["text"]) < 120
        if buffer and (is_table or is_heading or item["block"] != block):
            yield ElementType.TEXT, " ".join(buffer), list(path)
            buffer = []
        if is_table:
            if markdown := markdown_table(item.extract()):
                yield ElementType.TABLE, markdown, list(path)
        elif is_heading:
            push_heading(path, levels, item["text"], level=100 - int(item["size"]))
            yield ElementType.HEADING, item["text"], list(path)
        else:
            block = item["block"]
            buffer.append(item["text"])
    if buffer:
        yield ElementType.TEXT, " ".join(buffer), list(path)


def load(data: bytes, doc_id: str, doc_name: str, file_type: str, settings: Settings) -> LoadedDocument:
    result = LoadedDocument()
    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        if pdf.needs_pass:
            raise ValueError("encrypted PDF")
        if len(pdf) > settings.max_pages:
            raise FileTooLargeError(f"PDF has {len(pdf)} pages; the limit is {settings.max_pages}.")
        pages = [_lines(page) for page in pdf]
        sizes: Counter[float] = Counter()
        for lines in pages:
            for line in lines:
                sizes[round(line["size"], 1)] += len(line["text"])
        body_size = sizes.most_common(1)[0][0] if sizes else 10.0
        repeated = Counter(_normalise(ln["text"]) for lines in pages for ln in lines if ln["margin"])
        boilerplate = {text for text, n in repeated.items() if n > 1}

        path: list[str] = []
        levels: list[int] = []
        seen_xrefs: set[int] = set()
        for number, (page, lines) in enumerate(zip(pdf, pages, strict=True), start=1):
            figures = []
            full_page_image = False
            for info in page.get_image_info(xrefs=True):
                if abs(pymupdf.Rect(info["bbox"]) & page.rect) > abs(page.rect) * FULL_PAGE_IMAGE_RATIO:
                    full_page_image = True  # a scan: OCR reads it, so it is not captioned separately
                elif info["xref"] and info["xref"] not in seen_xrefs:
                    seen_xrefs.add(info["xref"])
                    figures.append(info["xref"])

            native_chars = sum(len(ln["text"]) for ln in lines if not ln["margin"])
            body = [ln for ln in lines if not (ln["margin"] and _normalise(ln["text"]) in boilerplate)]
            tables = [] if full_page_image else page.find_tables().tables
            for kind, text, section in _page_elements(body, tables, body_size, path, levels):
                result.elements.append(
                    Element(kind, text, doc_id, doc_name, file_type, page=number, section_path=section)
                )

            context = " ".join(ln["text"] for ln in body)[:600]
            for xref in figures:
                image = pdf.extract_image(xref)["image"]
                result.images.append(ImageAsset(image, context, page=number, section_path=list(path)))
            if full_page_image or native_chars < settings.ocr_min_text_chars:
                png = page.get_pixmap(dpi=OCR_DPI).tobytes("png")
                result.ocr_pages.append(OcrPage(number, png, list(path)))
    return result
