"""The four tools bound to the agent."""

from __future__ import annotations

from langchain_core.tools import BaseTool

from app.config import Settings
from app.retrieval.retriever import HybridRetriever, RetrievalMode
from app.tools.coverage_check import check_coverage_criteria_tool
from app.tools.icd10_lookup import icd10_lookup_tool
from app.tools.risk_calculator import risk_score_calculator_tool
from app.tools.search_documents import search_documents_tool


def build_tools(retriever: HybridRetriever, settings: Settings, mode: RetrievalMode) -> list[BaseTool]:
    return [
        search_documents_tool(retriever, settings, mode),
        icd10_lookup_tool(settings),
        risk_score_calculator_tool(settings),
        check_coverage_criteria_tool(settings),
    ]
