"""The MCP server that owns every tool.

It lives in the API process because the embedded vector store allows only one process to open it.
"""

from __future__ import annotations

import logging

from mcp.server.fastmcp import FastMCP

from app.agent.deps import AgentDeps
from app.retrieval.retriever import RetrievalMode
from app.tools import coverage_check, general_knowledge, icd10_lookup, query_tables, risk_calculator, search_documents

SERVER_NAME = "raapid-clinical-tools"


def build_server(deps: AgentDeps, mode: RetrievalMode = "hybrid_rerank") -> FastMCP:
    # stateless JSON over HTTP, for the optional external endpoint; the agent itself connects in memory
    server = FastMCP(SERVER_NAME, log_level="WARNING", stateless_http=True, json_response=True)
    logging.getLogger("mcp").setLevel(logging.WARNING)
    search_documents.register(server, deps.retriever, deps.settings, mode)
    icd10_lookup.register(server, deps.settings)
    risk_calculator.register(server, deps.settings)
    coverage_check.register(server, deps.settings)
    if deps.tables:
        query_tables.register(server, deps, deps.tables)  # only offered once a spreadsheet is loaded
    if deps.settings.general_fallback:
        general_knowledge.register(server, deps)
    return server
