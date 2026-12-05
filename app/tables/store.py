"""Uploaded spreadsheets in SQLite, with a catalog and a read-only door for generated SQL."""

from __future__ import annotations

import json
import re
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from app.tables.reader import SheetTable

CATALOG = "_catalog"
_SAMPLES = 3
_ALLOWED = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION}


class QueryError(Exception):
    """The SQL was refused or failed. The message is safe to show the model."""


@dataclass
class Column:
    name: str
    type: str
    header: str
    samples: list


@dataclass
class TableInfo:
    name: str
    doc_id: str
    doc_name: str
    sheet: str
    rows: int
    columns: list[Column]


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[tuple]
    truncated: bool
    tables: list[str]  # the tables the query actually read


def identifier(text: str, fallback: str) -> str:
    """A lower-case SQL name made only of letters, digits and underscores."""
    slug = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:40]
    if not slug:
        return fallback
    return slug if slug[0].isalpha() else f"c_{slug}"


def _unique(name: str, taken: set[str]) -> str:
    candidate, n = name, 2
    while candidate in taken:
        candidate, n = f"{name}_{n}", n + 1
    taken.add(candidate)
    return candidate


def _sql_type(values: list) -> str:
    present = [v for v in values if v is not None]
    if present and all(isinstance(v, int) for v in present):
        return "INTEGER"
    return "REAL" if present and all(isinstance(v, int | float) for v in present) else "TEXT"


class TableStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def _writer(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=30)
        connection.execute(
            f"CREATE TABLE IF NOT EXISTS {CATALOG} "
            "(name TEXT PRIMARY KEY, doc_id TEXT, doc_name TEXT, sheet TEXT, rows INTEGER, columns TEXT)"
        )
        return connection

    def replace(self, doc_id: str, doc_name: str, tables: list[SheetTable]) -> int:
        """Store a document's tables, replacing any it already had. Returns how many were stored."""
        with closing(self._writer()) as db, db:
            self._drop(db, doc_id)
            taken = {row[0] for row in db.execute(f"SELECT name FROM {CATALOG}")}
            for table in tables:
                name = _unique(f"{identifier(table.sheet, 'sheet')}_{doc_id[:6]}", taken)
                seen: set[str] = set()
                columns = []
                for index, header in enumerate(table.header):
                    values = [row[index] for row in table.rows]
                    samples = [
                        v[:40] if isinstance(v, str) else v
                        for v in list(dict.fromkeys(v for v in values if v is not None))[:_SAMPLES]
                    ]
                    column = _unique(identifier(header, f"column_{index + 1}"), seen)
                    columns.append(Column(column, _sql_type(values), header, samples))
                fields = ", ".join(f'"{c.name}" {c.type}' for c in columns)
                db.execute(f'CREATE TABLE "{name}" ({fields})')
                db.executemany(f'INSERT INTO "{name}" VALUES ({", ".join("?" * len(columns))})', table.rows)
                db.execute(
                    f"INSERT INTO {CATALOG} VALUES (?, ?, ?, ?, ?, ?)",
                    (name, doc_id, doc_name, table.sheet, len(table.rows), json.dumps([vars(c) for c in columns])),
                )
        return len(tables)

    @staticmethod
    def _drop(db: sqlite3.Connection, doc_id: str) -> None:
        for (name,) in db.execute(f"SELECT name FROM {CATALOG} WHERE doc_id = ?", (doc_id,)).fetchall():
            db.execute(f'DROP TABLE IF EXISTS "{name}"')
        db.execute(f"DELETE FROM {CATALOG} WHERE doc_id = ?", (doc_id,))

    def drop(self, doc_id: str) -> None:
        if self.path.exists():
            with closing(self._writer()) as db, db:
                self._drop(db, doc_id)

    def catalog(self) -> list[TableInfo]:
        if not self.path.exists():
            return []
        with closing(self._writer()) as db:
            rows = db.execute(f"SELECT name, doc_id, doc_name, sheet, rows, columns FROM {CATALOG} ORDER BY name")
            return [TableInfo(*row[:5], [Column(**c) for c in json.loads(row[5])]) for row in rows]

    def query(self, sql: str, max_rows: int, limit_s: float) -> QueryResult:
        """Run one read-only SELECT over the uploaded tables. Everything else is refused by SQLite itself."""
        names = {t.name for t in self.catalog()}
        if not names:
            raise QueryError("no spreadsheet tables are loaded")
        read: dict[str, None] = {}

        def authorize(action, first, second, database, trigger):
            if action not in _ALLOWED:
                return sqlite3.SQLITE_DENY
            if action == sqlite3.SQLITE_READ:
                if first not in names:
                    return sqlite3.SQLITE_DENY
                read[first] = None
            if action == sqlite3.SQLITE_FUNCTION and str(second).lower() == "load_extension":
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        deadline = time.monotonic() + limit_s
        with closing(sqlite3.connect(f"{self.path.resolve().as_uri()}?mode=ro", uri=True)) as db:
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1_000_000)  # no giant generated values
            db.set_authorizer(authorize)
            db.set_progress_handler(lambda: time.monotonic() > deadline, 10_000)
            try:
                cursor = db.execute(sql)  # raises if there is more than one statement
                if cursor.description is None:
                    raise QueryError("only SELECT statements are allowed")
                rows = cursor.fetchmany(max_rows + 1)
            except (sqlite3.Error, sqlite3.Warning) as exc:
                raise QueryError(str(exc)) from exc
            columns = [d[0] for d in cursor.description]
        return QueryResult(columns, rows[:max_rows], len(rows) > max_rows, list(read))
