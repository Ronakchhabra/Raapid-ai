"""general_knowledge: unverified background after a refusal. The server calls it; the model is never offered it."""

from __future__ import annotations

import re
from typing import Annotated

from langchain_core.messages import HumanMessage, SystemMessage
from mcp.server.fastmcp import FastMCP
from pydantic import Field

from app.agent.deps import AgentDeps
from app.skills import load_skill
from app.tools.base import ToolError, ToolReply, ToolResult, run_tool

NAME = "general_knowledge"
CITATION = re.compile(r"\[\s*C\d[^\]]*\]")


def register(server: FastMCP, deps: AgentDeps) -> None:
    @server.tool(description="General background that is NOT from the documents. Unverified; never evidence.")
    async def general_knowledge(
        query: Annotated[str, Field(description="The question the documents could not answer")],
    ) -> ToolReply:
        async def work() -> ToolResult:
            model, name = deps.llm(False)
            messages = [SystemMessage(load_skill("general-knowledge").instructions), HumanMessage(query)]
            reply = await deps.invoke(model, messages, name)
            # A marker would look like a source; this text has none.
            text = CITATION.sub("", str(reply.text)).strip()
            if not text:
                raise ToolError("the model returned nothing")
            return {"text": text}, "unverified background, not from the documents", []

        return await run_tool(NAME, {"query": query}, work, deps.settings.search_timeout_s)
