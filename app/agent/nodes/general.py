"""Optional general-knowledge reply after a refusal (`GENERAL_FALLBACK=true`).

The turn stays `refused`: nothing here is grounded, cited or verified, so it travels in its own field,
`general_answer`, which the UI shows apart from answers. It is not added to the conversation memory.
"""

from __future__ import annotations

import logging
import re

from langchain_core.messages import HumanMessage, SystemMessage

from app.agent.deps import AgentDeps
from app.agent.state import AgentState
from app.llm import progress
from app.prompts import load_prompt

log = logging.getLogger(__name__)

REASON = "includes general knowledge that is not from the documents"
CITATION = re.compile(r"\[\s*C\d[^\]]*\]")


def wanted(deps: AgentDeps, state: AgentState) -> bool:
    return deps.settings.general_fallback and (state.get("result") or {}).get("status") == "refused"


def make_general(deps: AgentDeps):
    async def general(state: AgentState) -> dict:
        progress.emit("step", "Not in the documents, asking the model for general knowledge")
        result = state["result"]
        messages = [SystemMessage(load_prompt("v1_general")), HumanMessage(state["standalone_query"])]
        try:
            model, name = deps.llm(False)
            reply = await deps.invoke(model, messages, name)
        except Exception:  # noqa: BLE001 - an optional extra must never turn a clean refusal into an error
            log.warning("general-knowledge reply failed", exc_info=True)
            return {}
        # A marker would look like a source; this text has none.
        text = CITATION.sub("", str(reply.text)).strip()
        if not text:
            return {}
        reasons = [*result.get("review_reasons", []), REASON]
        return {"result": {**result, "general_answer": text, "needs_human_review": True, "review_reasons": reasons}}

    return general
