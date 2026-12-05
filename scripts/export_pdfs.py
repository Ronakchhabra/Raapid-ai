"""Export the two page-limited documents to PDF and check the limit."""

from __future__ import annotations

from pathlib import Path

import markdown
import pymupdf
from xhtml2pdf import pisa

DOCS = Path(__file__).resolve().parent.parent / "docs"
EXPORTS = {"ARCHITECTURE_NOTE.md": "Architecture_Note.pdf", "../RAAPID_AI_TASK2.md": "Task2_Written_Answers.pdf"}
MAX_PAGES = 2
STYLE = """
@page { size: A4; margin: 1.4cm; }
body { font-family: Helvetica; font-size: 8.8pt; line-height: 1.25; }
h1 { font-size: 14pt; margin: 0 0 4pt 0; }
h2 { font-size: 10.5pt; margin: 7pt 0 2pt 0; }
p, ul, ol { margin: 0 0 4pt 0; }
table { border-collapse: collapse; margin-bottom: 5pt; }
th, td { border: 0.5pt solid #888; padding: 2pt 3pt; text-align: left; }
code, pre { font-family: Courier; font-size: 8pt; }
"""


def export(source: Path, target: Path) -> int:
    body = markdown.markdown(source.read_text(encoding="utf-8"), extensions=["tables", "fenced_code"])
    with target.open("wb") as handle:
        result = pisa.CreatePDF(f"<html><head><style>{STYLE}</style></head><body>{body}</body></html>", dest=handle)
    if result.err:
        raise SystemExit(f"PDF export failed for {source.name}")
    with pymupdf.open(target) as pdf:
        return pdf.page_count


def main() -> None:
    too_long = []
    for source, target in EXPORTS.items():
        pages = export(DOCS / source, DOCS / target)
        print(f"{target}: {pages} page(s)")
        if pages > MAX_PAGES:
            too_long.append(f"{target} has {pages} pages")
    if too_long:
        raise SystemExit(f"over the {MAX_PAGES}-page limit: {', '.join(too_long)}")


if __name__ == "__main__":
    main()
