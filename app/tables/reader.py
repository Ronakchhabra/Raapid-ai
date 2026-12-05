"""Turn XLSX and CSV files into plain tables: a header row and typed rows."""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from datetime import date, datetime

from openpyxl import load_workbook

SPREADSHEET_TYPES = ("xlsx", "csv")


@dataclass
class SheetTable:
    sheet: str
    header: list[str]
    rows: list[list[object]]


def blocks(rows: list[tuple]) -> list[list[list[object]]]:
    """Split a sheet into blocks separated by empty rows."""
    found: list[list[list[object]]] = [[]]
    for row in rows:
        values = list(row)
        while values and values[-1] in (None, ""):
            values.pop()
        if values:
            found[-1].append(values)
        elif found[-1]:
            found.append([])
    return [b for b in found if b]


def csv_rows(data: bytes) -> list[tuple]:
    text = data.decode("utf-8-sig")
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    return [tuple(cell.strip() for cell in row) for row in csv.reader(io.StringIO(text), dialect)]


def _number(text: str) -> int | float | None:
    digits = text.lstrip("+-")
    if digits.startswith("0") and digits[1:2].isdigit():  # a leading zero marks an identifier, not a quantity
        return None
    for convert in (int, float):
        try:
            value = convert(text)
        except ValueError:
            continue
        return value if value == value and abs(value) < 1e18 else None
    return None


def _cell(value: object) -> object:
    if isinstance(value, datetime):
        return value.date().isoformat() if value.time().isoformat() == "00:00:00" else value.isoformat(" ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, str):
        return value.strip() or None
    return value if value is None or isinstance(value, int | float) else str(value)


def _typed(rows: list[list[object]], width: int) -> list[list[object]]:
    """Pad rows to the header's width; a column of numeric text (CSV) becomes numbers."""
    cells = [[_cell(v) for v in (row + [None] * width)[:width]] for row in rows]
    for index in range(width):
        values = [row[index] for row in cells if row[index] is not None]
        if values and all(isinstance(v, str) and _number(v) is not None for v in values):
            for row in cells:
                row[index] = None if row[index] is None else _number(row[index])
    return cells


def read_tables(data: bytes, file_type: str) -> list[SheetTable]:
    if file_type == "csv":
        sheets = [("data", csv_rows(data))]
    else:
        workbook = load_workbook(io.BytesIO(data), data_only=True)
        sheets = [(s.title, list(s.iter_rows(values_only=True))) for s in workbook.worksheets]
    tables = []
    for sheet, rows in sheets:
        for block in blocks(rows):
            if len(block) < 2:  # a lone note or footer line
                continue
            header = [str(v) if v is not None else "" for v in block[0]]
            tables.append(SheetTable(sheet, header, _typed(block[1:], len(header))))
    return tables
