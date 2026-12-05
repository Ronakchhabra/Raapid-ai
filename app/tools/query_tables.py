"""query_tables: text-to-SQL over uploaded spreadsheets, run by the agents in `app/tables/agents.py`."""

from __future__ import annotations

import re
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from app.agent.deps import AgentDeps
from app.tables.agents import ask_tables
from app.tables.store import TableInfo, TableStore
from app.tools.base import ToolReply, run_tool

NAME = "query_tables"
_MAX_LISTING = 2000


def description(catalog: list[TableInfo]) -> str:
    """Tell the model what can be queried. Sheet names come from uploads, so only plain characters pass."""
    listing = "; ".join(
        f"{t.doc_name} / {re.sub(r'[^A-Za-z0-9_ -]', '', t.sheet)} ({', '.join(c.name for c in t.columns)})"
        for t in catalog
    )
    return (
        "Answer a question about uploaded spreadsheets with SQL: counts, sums, averages, filters, rankings, "
        f"trends and row lookups. Returns the matching rows as citable evidence. Tables: {listing[:_MAX_LISTING]}"
    )


def register(server: FastMCP, deps: AgentDeps, store: TableStore) -> None:
    catalog = store.catalog()
    if not catalog:  # nothing to query, so the tool is not offered
        return

    @server.tool(description=description(catalog))
    async def query_tables(
        question: Annotated[str, Field(description="A complete question to answer from the spreadsheet rows")],
    ) -> ToolReply:
        work = lambda: ask_tables(deps, store, question)  # noqa: E731
        return await run_tool(NAME, {"question": question}, work, deps.settings.sql_timeout_s)
