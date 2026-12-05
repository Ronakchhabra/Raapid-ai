"""search_documents: hybrid retrieval over the ingested corpus."""

from __future__ import annotations

import asyncio
from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from app.config import Settings
from app.retrieval.retriever import HybridRetriever, RetrievalMode
from app.tools.base import ToolReply, ToolResult, run_tool


def register(
    server: FastMCP, retriever: HybridRetriever, settings: Settings, mode: RetrievalMode = "hybrid_rerank"
) -> None:
    @server.tool(description="Search the document corpus. Returns labelled snippets that can be cited.")
    async def search_documents(
        query: Annotated[str, Field(description="What to look for, in the words a document would use")],
        modality: Annotated[
            Literal["text", "table", "image", "ocr", "notes"] | None,
            Field(description="Restrict to one content type; usually leave unset"),
        ] = None,
        doc_name: Annotated[
            str | None, Field(description="Restrict to one exact file name; usually leave unset")
        ] = None,
    ) -> ToolReply:
        def body() -> ToolResult:
            filters = {"modality": [modality] if modality else [], "doc_name": [doc_name] if doc_name else []}
            chunks = retriever.search(query, mode=mode, filters=filters)
            names = sorted({c.doc_name for c in chunks})
            summary = f"{len(chunks)} chunks from {', '.join(names)}" if chunks else "no relevant chunks found"
            return {"result_count": len(chunks)}, summary, chunks

        args = {"query": query, "modality": modality, "doc_name": doc_name}
        return await run_tool("search_documents", args, lambda: asyncio.to_thread(body), settings.search_timeout_s)
