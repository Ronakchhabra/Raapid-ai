"""Entry nodes: the PHI checkpoint and follow-up rewriting."""

from __future__ import annotations

import logging

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.types import interrupt
from pydantic import BaseModel

from app.agent.deps import AgentDeps
from app.agent.state import AgentState
from app.llm.gemini import GeminiUnavailableError, MissingApiKeyError
from app.schemas.answer import Confidence, PhiInfo
from app.skills import load_skill

log = logging.getLogger(__name__)


class StandaloneQuery(BaseModel):
    standalone_query: str


def format_history(summary: str, history: list[dict]) -> str:
    lines = [f"Summary of earlier turns: {summary}"] if summary else []
    for turn in history:
        sources = f" (sources: {', '.join(turn['documents'])})" if turn.get("documents") else ""
        lines += [f"User: {turn['user']}", f"Assistant: {turn['assistant']}{sources}"]
    return "\n".join(lines)


def cancelled_result(phi: dict) -> dict:
    return {
        "status": "cancelled",
        "answer": "Cancelled. Nothing was sent to the model.",
        "confidence": Confidence(score=0.0, level="low", reasons=["cancelled by the user"]).model_dump(),
        "needs_human_review": False,
        "phi": PhiInfo(**phi).model_dump(),
    }


def make_phi_guard(deps: AgentDeps):
    async def phi_guard(state: AgentState) -> dict:
        message, policy = state["user_message"], state["phi_policy"]
        entities = deps.phi.detect(message)
        phi = {"detected": bool(entities), "entity_types": sorted({e.type for e in entities}), "action": "none"}
        if not entities:
            return {"phi": phi, "effective_message": message}
        if policy == "allow":
            return {"phi": {**phi, "action": "allowed"}, "effective_message": message}
        redacted = deps.phi.redact(message, entities)
        if policy == "auto_redact":
            return {"phi": {**phi, "action": "redacted"}, "effective_message": redacted}
        # Human checkpoint. The node re-runs on resume and `interrupt` then returns the decision.
        decision = interrupt(
            {"type": "phi_review", "entities": [e.model_dump() for e in entities], "redacted_preview": redacted}
        )
        if decision == "proceed":
            return {"phi": {**phi, "action": "proceeded"}, "effective_message": message}
        if decision == "redact":
            return {"phi": {**phi, "action": "redacted"}, "effective_message": redacted}
        phi["action"] = "cancelled"  # anything unrecognised is treated as cancel: fail closed
        return {"phi": phi, "effective_message": "", "result": cancelled_result(phi)}

    return phi_guard


def make_contextualize(deps: AgentDeps):
    async def contextualize(state: AgentState) -> dict:
        message = state["effective_message"]
        context = format_history(state.get("summary", ""), state.get("history", []))
        if not context:
            return {"standalone_query": message}
        prompt = [
            SystemMessage(load_skill("contextualize-question").instructions),
            HumanMessage(f"{context}\n\nLatest message: {message}"),
        ]
        try:
            parsed, _, _ = await deps.structured(StandaloneQuery, prompt, light=True)
        except (GeminiUnavailableError, MissingApiKeyError):
            raise
        except Exception:
            log.warning("follow-up rewrite failed; using the message as written", exc_info=True)
            parsed = None
        return {"standalone_query": parsed.standalone_query.strip() if parsed else message}

    return contextualize
