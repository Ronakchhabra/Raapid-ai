"""Spreadsheets in SQLite and the text-to-SQL agents, with a scripted model."""

import json

import pytest

from app.tables.reader import SheetTable, read_tables
from app.tables.store import QueryError, TableStore
from app.tools.client import with_tools
from app.tools.server import build_server
from tests.fakes import done, tool_call

CSV = b"Region;Orders;Code\nNorth;5;007\nSouth;12;010\n"


@pytest.fixture
def store(tmp_path):
    built = TableStore(tmp_path / "tables.db")
    built.replace("abc123def", "orders.csv", read_tables(CSV, "csv"))
    return built


def query(store, sql, rows=50):
    return store.query(sql, rows, 5)


def test_csv_numbers_are_typed_and_identifiers_stay_text(store):
    (table,) = store.catalog()
    assert [(c.name, c.type) for c in table.columns] == [("region", "TEXT"), ("orders", "INTEGER"), ("code", "TEXT")]
    result = query(store, f"SELECT SUM(orders), MIN(code) FROM {table.name}")
    assert result.rows == [(17, "007")] and result.tables == [table.name]


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM {t}",
        "DROP TABLE {t}",
        "UPDATE {t} SET orders = 0",
        "SELECT 1; DROP TABLE {t}",
        "ATTACH DATABASE 'x.db' AS x",
        "PRAGMA table_info({t})",
        "SELECT * FROM _catalog",
        "SELECT * FROM sqlite_master",
        "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) SELECT count(*) FROM n",
    ],
)
def test_only_reading_the_uploaded_tables_is_possible(store, sql):
    name = store.catalog()[0].name
    with pytest.raises(QueryError):
        query(store, sql.format(t=name))
    assert query(store, f"SELECT COUNT(*) FROM {name}").rows == [(2,)]


def test_results_are_capped(store):
    result = query(store, f"SELECT * FROM {store.catalog()[0].name}", rows=1)
    assert len(result.rows) == 1 and result.truncated


def test_replacing_and_dropping(store):
    store.replace("abc123def", "orders.csv", [SheetTable("data", ["a"], [[1]])])
    assert [t.rows for t in store.catalog()] == [1]
    store.drop("abc123def")
    assert store.catalog() == []


def test_the_sample_workbook_is_loaded_and_offered_as_a_tool(services):
    names = {t.name for t in services.runner.deps.tables.catalog()}
    assert any(n.startswith("lab_results_") for n in names) and any(n.startswith("medications_") for n in names)


async def test_the_tool_description_lists_the_tables(services):
    async def work(tools):
        return next(t.description for t in tools if t.name == "query_tables")

    assert "medications" in (await with_tools(build_server(services.runner.deps), work)).lower()


def table(services, prefix):
    return next(t.name for t in services.runner.deps.tables.catalog() if t.name.startswith(prefix))


async def run_sql(services, chat, queries):
    name = table(services, "medications_")
    plan = json.dumps({"answerable": True, "tables": [name], "steps": ["count rows"]})
    replies = [json.dumps({"sql": q.format(t=name)}) for q in queries]
    chat.script = [plan, *replies, json.dumps({"summary": "done"})]

    async def work(tools):
        tool = next(t for t in tools if t.name == "query_tables")
        call = {"name": tool.name, "args": {"question": "How many medications?"}, "id": "1", "type": "tool_call"}
        return await tool.ainvoke(call)

    return (await with_tools(build_server(services.runner.deps), work)).artifact["structured_content"]


async def test_a_failing_query_is_fixed(services, chat):
    reply = await run_sql(services, chat, ["SELECT nope FROM {t}", "SELECT COUNT(*) AS medications FROM {t}"])
    assert reply["record"]["status"] == "ok" and reply["data"]["fixes"] == 1 and not chat.script
    assert "| medications |" in reply["chunks"][0]["text"] and "SQL: SELECT" in reply["chunks"][0]["text"]


async def test_the_fixer_gives_up(services, chat):
    reply = await run_sql(services, chat, ["DELETE FROM {t}"] * 3)
    assert reply["record"]["status"] == "error" and "after 2 fix(es)" in reply["record"]["result_summary"]


async def test_the_agent_can_cite_a_query_result(services, chat):
    name = table(services, "medications_")

    def draft(messages):
        text = messages[-1].content
        label = next(part.split('"')[0] for part in text.split('<document id="')[1:] if "Result of a SQL query" in part)
        claim = {"statement": "There are medication rows.", "citation_ids": [label], "support_quote": "| medications |"}
        return json.dumps(
            {
                "status": "answered",
                "answer_markdown": f"Counted [{label}].",
                "claims": [claim],
                "self_confidence": "high",
            }
        )

    chat.script = [
        tool_call("search_documents", {"query": "medications"}),
        tool_call("query_tables", {"question": "How many medications are listed?"}, "call-2"),
        json.dumps({"answerable": True, "tables": [name], "steps": ["count"]}),
        json.dumps({"sql": f"SELECT COUNT(*) AS medications FROM {name}"}),
        json.dumps({"summary": "counted"}),
        done(),
        draft,
    ]
    outcome = await services.runner.run("sql-test", "How many medications are listed?", phi_policy="allow")
    answer = outcome.answer
    assert [c.tool for c in answer.tool_calls] == ["search_documents", "query_tables"]
    assert answer.status == "answered" and answer.citations[0].section == "SQL query result"


def test_deleting_the_workbook_drops_its_tables(services):
    workbook = next(d for d in services.pipeline.registry.all() if d.file_type == "xlsx")
    assert workbook.counts["sql_tables"] >= 3
    services.pipeline.delete(workbook.doc_id)
    assert services.runner.deps.tables.catalog() == []


def test_a_csv_upload_becomes_text_and_a_table(services):
    record, needed = services.pipeline.register(CSV, "orders.csv")
    assert needed and services.pipeline.process(record.doc_id).counts["sql_tables"] == 1
