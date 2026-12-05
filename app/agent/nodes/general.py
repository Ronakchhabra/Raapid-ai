"""Optional last step after a refusal: general background from the `general_knowledge` MCP tool, kept apart.

The grounded result is not touched. The status stays `refused`, nothing here is cited or verified, and the reply
goes in its own field so that no reader or caller can take it for an answer from the documents. The server makes
the call, never the model: it must not replace searching.
"""

from __future__ import annotations

import uuid

from langchain_core.tools import BaseTool

from app.agent.deps import AgentDeps
from app.agent.state import AgentState
from app.llm import progress
from app.tools.general_knowledge import NAME as TOOL

REASON = "includes general knowledge that is not from the documents"


def wanted(deps: AgentDeps, state: AgentState) -> bool:
    return deps.settings.general_fallback and (state.get("result") or {}).get("status") == "refused"


def make_general(tool: BaseTool | None):
    async def general(state: AgentState) -> dict:
        progress.emit("step", "Not in the documents")
        call = {"name": TOOL, "args": {"query": state["standalone_query"]}, "type": "tool_call"}
        message = await tool.ainvoke({**call, "id": f"general-{uuid.uuid4().hex[:8]}"})
        reply = (message.artifact or {}).get("structured_content")
        if not reply:
            return {}
        result = state["result"]
        result = {**result, "tool_calls": [*result.get("tool_calls", []), reply["record"]]}
        if text := reply["data"].get("text"):
            reasons = [*result.get("review_reasons", []), REASON]
            result |= {"general_answer": text, "needs_human_review": True, "review_reasons": reasons}
        return {"result": result}

    return general
