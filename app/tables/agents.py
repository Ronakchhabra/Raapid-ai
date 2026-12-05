"""Text-to-SQL as a small graph: planner -> generator -> executor -> answer, with an error fixer.

Four of the steps are model agents, each with its own skill. The executor is plain code against a read-only
connection: whether a query is safe is never a model's decision.

    plan -> generate -> execute -> answer
                          |  ^
                          v  |
                          fix
"""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import TypedDict

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from app.agent.deps import AgentDeps
from app.ingestion.loaders.common import markdown_table
from app.llm import progress
from app.retrieval.retriever import RetrievedChunk
from app.skills import load_skill
from app.tables.store import QueryError, QueryResult, TableInfo, TableStore
from app.tools.base import ToolError, ToolResult


class SqlPlan(BaseModel):
    answerable: bool = Field(description="Whether these tables can answer the question")
    tables: list[str] = Field(default_factory=list, description="Names of the tables needed")
    steps: list[str] = Field(default_factory=list, description="Short steps the query must perform")
    reason: str = ""


class SqlQuery(BaseModel):
    sql: str = Field(description="One SQLite SELECT statement")


class SqlSummary(BaseModel):
    summary: str


class SqlState(TypedDict, total=False):
    question: str
    plan: SqlPlan
    sql: str
    error: str
    fixes: int
    result: QueryResult
    summary: str


def describe(tables: list[TableInfo]) -> str:
    lines = []
    for table in tables:
        lines.append(f'table {table.name} (file "{table.doc_name}", sheet "{table.sheet}", {table.rows} rows)')
        for c in table.columns:
            lines.append(f"  {c.name} {c.type} -- header {c.header!r}, e.g. {json.dumps(c.samples)}")
    return "\n".join(lines)


def _data(text: str) -> str:
    return f"<tool_data>\n{text.replace('</tool_data', '< /tool_data')}\n</tool_data>"


async def _ask(deps: AgentDeps, skill: str, schema: type[BaseModel], request: str, *, light: bool = False):
    messages = [SystemMessage(load_skill(skill).instructions), HumanMessage(request)]
    parsed, _, error = await deps.structured(schema, messages, light=light)
    if parsed is None:
        raise ToolError(f"the {skill} agent gave no usable reply: {error}")
    return parsed


def build_sql_graph(deps: AgentDeps, store: TableStore, catalog: list[TableInfo]):
    settings = deps.settings

    def chosen(plan: SqlPlan) -> str:
        return describe([t for t in catalog if t.name in plan.tables] or catalog)

    async def plan(state: SqlState) -> dict:
        progress.emit("step", "SQL planner: choosing tables and steps")
        request = f"Question: {state['question']}\n\nTables:\n{_data(describe(catalog))}"
        decided = await _ask(deps, "sql-planner", SqlPlan, request, light=True)
        if not decided.answerable:
            raise ToolError(f"the spreadsheets cannot answer this: {decided.reason or 'no suitable table'}")
        return {"plan": decided}

    async def generate(state: SqlState) -> dict:
        progress.emit("step", "SQL generator: writing the query")
        steps = "\n".join(f"- {s}" for s in state["plan"].steps)
        request = f"Question: {state['question']}\n\nPlan:\n{steps}\n\nTables:\n{_data(chosen(state['plan']))}"
        return {"sql": (await _ask(deps, "sql-generator", SqlQuery, request)).sql}

    async def execute(state: SqlState) -> dict:
        progress.emit("step", "SQL executor: running it read-only")
        try:
            result = await asyncio.to_thread(
                store.query, state["sql"], settings.sql_max_rows, settings.sql_query_limit_s
            )
        except QueryError as exc:
            return {"error": str(exc)}
        return {"result": result, "error": ""}

    async def fix(state: SqlState) -> dict:
        progress.emit("step", f"SQL error fixer: correcting the query ({state['error']})")
        request = (
            f"Question: {state['question']}\n\nFailed query:\n{state['sql']}\n\nDatabase error: {state['error']}"
            f"\n\nTables:\n{_data(chosen(state['plan']))}"
        )
        return {"sql": (await _ask(deps, "sql-fixer", SqlQuery, request)).sql, "fixes": state.get("fixes", 0) + 1}

    async def answer(state: SqlState) -> dict:
        progress.emit("step", "SQL answer agent: summarising the rows")
        result = state["result"]
        more = " (more rows exist)" if result.truncated else ""
        request = (
            f"Question: {state['question']}\n\nQuery:\n{state['sql']}\n\n"
            f"Rows{more}:\n{_data(markdown_table([result.columns, *result.rows]))}"
        )
        return {"summary": (await _ask(deps, "sql-answer", SqlSummary, request, light=True)).summary}

    def after_execute(state: SqlState) -> str:
        if not state["error"]:
            return "answer"
        return "fix" if state.get("fixes", 0) < settings.sql_max_fixes else END

    graph = StateGraph(SqlState)
    for name, node in [("plan", plan), ("generate", generate), ("execute", execute), ("fix", fix), ("answer", answer)]:
        graph.add_node(name, node)
    graph.add_edge(START, "plan")
    graph.add_edge("plan", "generate")
    graph.add_edge("generate", "execute")
    graph.add_conditional_edges("execute", after_execute, ["answer", "fix", END])
    graph.add_edge("fix", "execute")
    graph.add_edge("answer", END)
    return graph.compile()


def evidence(sql: str, result: QueryResult, catalog: list[TableInfo]) -> RetrievedChunk:
    """The rows themselves, as a citable passage: the final answer quotes the data, not a model's retelling."""
    used = [t for t in catalog if t.name in result.tables] or catalog[:1]
    source = used[0]
    sheets = ", ".join(f"{t.doc_name} / {t.sheet}" for t in used)
    shown = f"{len(result.rows)} row(s){', truncated' if result.truncated else ''}"
    text = (
        f"Result of a SQL query over {sheets}: {shown}.\n"
        f"{markdown_table([result.columns, *result.rows])}\nSQL: {' '.join(sql.split())}"
    )
    return RetrievedChunk(
        chunk_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{source.doc_id}:{sql}")),
        doc_id=source.doc_id,
        doc_name=source.doc_name,
        sheet=source.sheet,
        section="SQL query result",
        modality="table",
        text=text,
        score=1.0,
    )


async def ask_tables(deps: AgentDeps, store: TableStore, question: str) -> ToolResult:
    catalog = store.catalog()
    state = await build_sql_graph(deps, store, catalog).ainvoke({"question": question})
    if state.get("error"):
        raise ToolError(f"no working query after {state.get('fixes', 0)} fix(es): {state['error']}")
    result, fixes = state["result"], state.get("fixes", 0)
    data = {"sql": state["sql"], "answer": state["summary"], "row_count": len(result.rows), "fixes": fixes}
    data["truncated"] = result.truncated
    summary = f"{len(result.rows)} row(s) from {', '.join(result.tables) or 'a constant query'}"
    summary += f" after {fixes} fix(es)" if fixes else ""
    return data, summary, [evidence(state["sql"], result, catalog)] if result.rows else []
