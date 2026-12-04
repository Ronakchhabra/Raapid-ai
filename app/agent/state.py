"""LangGraph state. Values are plain data so that checkpoints serialise cleanly."""

from __future__ import annotations

from typing import Annotated, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


def merge_timings(left: dict[str, float], right: dict[str, float]) -> dict[str, float]:
    return {k: round(left.get(k, 0) + right.get(k, 0), 1) for k in {*left, *right}}


class AgentState(TypedDict, total=False):
    # inputs
    session_id: str
    user_message: str
    history: list[dict]
    summary: str
    phi_policy: str
    prompt_version: str
    # working data
    effective_message: str  # after the PHI decision
    standalone_query: str
    phi: dict
    messages: Annotated[list[AnyMessage], add_messages]  # the agent <-> tools loop
    iterations: int
    force_search: bool
    rewrite_used: bool
    retrieved: dict[str, dict]  # label -> RetrievedChunk, accumulated over tool calls
    tool_calls: list[dict]
    tool_data: list[dict]
    draft: dict | None
    raw_draft: str
    validation_errors: list[str]
    repair_attempts: int
    # output
    result: dict | None  # a GroundedAnswer without `meta`
    timings: Annotated[dict[str, float], merge_timings]
