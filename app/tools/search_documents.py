"""search_documents: hybrid retrieval over the ingested corpus."""

from __future__ import annotations

from typing import Literal

from langchain_core.tools import BaseTool
from pydantic import BaseModel, Field

from app.config import Settings
from app.retrieval.retriever import HybridRetriever, RetrievalMode
from app.tools.base import ToolResult, make_tool


class SearchArgs(BaseModel):
    query: str = Field(description="What to look for, in the words a document would use")
    modality: Literal["text", "table", "image", "ocr", "notes"] | None = Field(
        default=None, description="Restrict to one content type; usually leave unset"
    )
    doc_name: str | None = Field(default=None, description="Restrict to one exact file name; usually leave unset")


def search_documents_tool(
    retriever: HybridRetriever, settings: Settings, mode: RetrievalMode = "hybrid_rerank"
) -> BaseTool:
    def body(query: str, modality: str | None = None, doc_name: str | None = None) -> ToolResult:
        filters = {"modality": [modality] if modality else [], "doc_name": [doc_name] if doc_name else []}
        chunks = retriever.search(query, mode=mode, filters=filters)
        names = sorted({c.doc_name for c in chunks})
        summary = f"{len(chunks)} chunks from {', '.join(names)}" if chunks else "no relevant chunks found"
        return {"result_count": len(chunks)}, summary, chunks

    return make_tool(
        "search_documents",
        "Search the document corpus. Returns labelled snippets that can be cited.",
        SearchArgs,
        body,
        settings,
        timeout_s=settings.search_timeout_s,
    )
