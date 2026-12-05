"""Optional general-knowledge reply after a refusal (`GENERAL_FALLBACK=true`).

The turn stays `refused`: nothing here is grounded, cited or verified, so it travels in its own field,
`general_answer`, which the UI shows apart from answers. It is not added to the conversation memory.
"""

from __future__ import annotations

import logging
import re
import time

from langchain_core.messages import HumanMessage, SystemMessage

from app.agent.deps import AgentDeps
from app.agent.state import AgentState
from app.llm import progress
from app.prompts import load_prompt

log = logging.getLogger(__name__)

TOOL = "general_knowledge"
REASON = "includes general knowledge that is not from the documents"
CITATION = re.compile(r"\[\s*C\d[^\]]*\]")


def wanted(deps: AgentDeps, state: AgentState) -> bool:
    return deps.settings.general_fallback and (state.get("result") or {}).get("status") == "refused"


def make_general(deps: AgentDeps):
    async def general(state: AgentState) -> dict:
        """Runs as a tool call that the server makes, never the model: it must not replace searching."""
        progress.emit("step", f"Not in the documents. Running {TOOL}")
        result, query = state["result"], state["standalone_query"]
        started = time.perf_counter()
        text, status, summary = "", "ok", "unverified background, not from the documents"
        try:
            model, name = deps.llm(False)
            reply = await deps.invoke(model, [SystemMessage(load_prompt("v1_general")), HumanMessage(query)], name)
            # A marker would look like a source; this text has none.
            text = CITATION.sub("", str(reply.text)).strip()
            if not text:
                status, summary = "error", "the model returned nothing"
        except Exception as exc:  # noqa: BLE001 - an optional extra must never turn a clean refusal into an error
            log.warning("general-knowledge reply failed", exc_info=True)
            status, summary = "error", f"{type(exc).__name__} while running {TOOL}"
        progress.emit("step", f"{TOOL}: {summary}")
        record = {
            "tool": TOOL,
            "args": {"query": query},
            "status": status,
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
            "result_summary": summary,
        }
        result = {**result, "tool_calls": [*result.get("tool_calls", []), record]}
        if text:
            reasons = [*result.get("review_reasons", []), REASON]
            result |= {"general_answer": text, "needs_human_review": True, "review_reasons": reasons}
        return {"result": result}

    return general
