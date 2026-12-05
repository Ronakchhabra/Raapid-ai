"""The agent graph and the runner that executes one turn of it."""

from __future__ import annotations

import inspect
import time
from dataclasses import dataclass, field

from langchain_core.tools import BaseTool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode
from langgraph.types import Command

from app.agent.deps import AgentDeps
from app.agent.nodes import answer, gather, general, guard
from app.agent.state import AgentState
from app.llm import gemini, progress
from app.logging import trace_id_var
from app.retrieval.retriever import RetrievalMode
from app.schemas.answer import GroundedAnswer, Meta
from app.skills import load_skill
from app.tools.client import with_tools
from app.tools.server import build_server

RECURSION_LIMIT = 60
# What the user is told when a step starts. Steps that finish instantly are not announced.
STEP_LABELS = {
    "phi_guard": "Checking the question for personal data",
    "agent": "Deciding what to look up",
    "rewrite": "Nothing relevant found, rephrasing the search",
    "generate": "Writing an answer from the retrieved sources",
    "validate": "Checking every citation and quote",
    "repair": "The check failed, correcting the answer",
}


def _timed(name: str, node):
    async def run(state: AgentState) -> dict:
        started = time.perf_counter()
        progress.emit("step", STEP_LABELS.get(name, ""))
        update = node(state)
        if inspect.isawaitable(update):
            update = await update
        return {**update, "timings": {name: (time.perf_counter() - started) * 1000}}

    return run


def build_graph(deps: AgentDeps, checkpointer: InMemorySaver, mcp_tools: list[BaseTool]):
    allowed = load_skill("gather-evidence").allowed_tools
    tools = [t for t in mcp_tools if t.name in allowed]  # what the model may choose from
    by_name = {t.name: t for t in mcp_tools}
    tool_node = ToolNode(tools)
    after_collect, after_grade = gather.make_routes(deps)

    async def run_tools(state: AgentState, config) -> dict:
        started = time.perf_counter()
        update = await tool_node.ainvoke(state, config)
        return {**update, "timings": {"tools": (time.perf_counter() - started) * 1000}}

    graph = StateGraph(AgentState)
    nodes = {
        "phi_guard": guard.make_phi_guard(deps),
        "contextualize": guard.make_contextualize(deps),
        "agent": gather.make_agent(deps, tools),
        "collect": gather.collect,
        "grade": lambda state: {},
        "rewrite": gather.make_rewrite(deps),
        "generate": answer.make_generate(deps),
        "validate": answer.validate,
        "repair": answer.make_repair(deps),
        "finalize": answer.finalize,
        "refuse": answer.refuse,
        "general": general.make_general(by_name.get(general.TOOL)),
    }
    for name, node in nodes.items():
        graph.add_node(name, _timed(name, node))
    graph.add_node("tools", run_tools)

    graph.add_edge(START, "phi_guard")
    graph.add_conditional_edges(
        "phi_guard", lambda s: END if s.get("result") else "contextualize", [END, "contextualize"]
    )
    graph.add_edge("contextualize", "agent")
    graph.add_conditional_edges("agent", gather.route_agent, ["tools", "grade"])
    graph.add_edge("tools", "collect")
    graph.add_conditional_edges("collect", after_collect, ["agent", "grade"])
    graph.add_conditional_edges("grade", after_grade, ["generate", "rewrite", "refuse"])
    graph.add_edge("rewrite", "agent")
    graph.add_edge("generate", "validate")
    graph.add_conditional_edges("validate", answer.make_after_validate(deps), ["repair", "finalize"])
    graph.add_edge("repair", "validate")

    def after_result(state: AgentState) -> str:
        return "general" if general.wanted(deps, state) else END

    graph.add_conditional_edges("finalize", after_result, ["general", END])
    graph.add_conditional_edges("refuse", after_result, ["general", END])
    graph.add_edge("general", END)
    return graph.compile(checkpointer=checkpointer)


@dataclass
class TurnOutcome:
    """Either a finished answer or a pause for the PHI decision."""

    answer: GroundedAnswer | None = None
    review: dict | None = None
    effective_message: str = ""
    retrieved: list[dict] = field(default_factory=list)  # every labelled chunk, for evaluation
    tool_data: list[dict] = field(default_factory=list)  # non-search tool results, for evaluation


class AgentRunner:
    def __init__(self, deps: AgentDeps) -> None:
        self.deps = deps
        self.checkpointer = InMemorySaver()

    async def _invoke(self, payload, config: dict, mode: RetrievalMode) -> dict:
        """One MCP session per turn: the tools are discovered from the server, then the graph runs."""

        async def work(tools: list[BaseTool]) -> dict:
            return await build_graph(self.deps, self.checkpointer, tools).ainvoke(payload, config)

        return await with_tools(build_server(self.deps, mode), work)

    def delete_thread(self, thread_id: str) -> None:
        self.checkpointer.delete_thread(thread_id)

    async def run(
        self,
        thread_id: str,
        message: str,
        *,
        session_id: str = "stateless",
        history: list[dict] | None = None,
        summary: str = "",
        phi_policy: str | None = None,
        prompt_version: str | None = None,
        mode: RetrievalMode = "hybrid_rerank",
    ) -> TurnOutcome:
        settings = self.deps.settings
        state: AgentState = {
            "session_id": session_id,
            "user_message": message,
            "history": history or [],
            "summary": summary,
            "phi_policy": phi_policy or settings.phi_policy,
            "prompt_version": prompt_version or settings.prompt_version,
        }
        return await self._execute(thread_id, state, mode)

    async def resume(self, thread_id: str, decision: str, mode: RetrievalMode = "hybrid_rerank") -> TurnOutcome:
        return await self._execute(thread_id, Command(resume=decision), mode)

    async def _execute(self, thread_id: str, payload, mode: RetrievalMode) -> TurnOutcome:
        config = {"configurable": {"thread_id": thread_id}, "recursion_limit": RECURSION_LIMIT}
        usage = gemini.start_usage_tracking()
        started = time.perf_counter()
        try:
            state = await self._invoke(payload, config, mode)
        except BaseException:
            self.delete_thread(thread_id)
            raise
        if interrupts := state.get("__interrupt__"):
            return TurnOutcome(review=interrupts[0].value)
        self.delete_thread(thread_id)  # a finished turn needs no checkpoint
        settings = self.deps.settings
        timings = {**state.get("timings", {}), "total": round((time.perf_counter() - started) * 1000, 1)}
        meta = Meta(
            prompt_version=state["prompt_version"],
            models={"chat": settings.gemini_chat_model, "light": settings.gemini_light_model},
            latency_ms=timings,
            tokens_in=usage.tokens_in,
            tokens_out=usage.tokens_out,
            est_cost_usd=usage.cost_usd(settings),
            retrieval_mode=mode,
            repair_attempts=state.get("repair_attempts", 0),
            trace_id=trace_id_var.get(),
        )
        return TurnOutcome(
            answer=GroundedAnswer(**state["result"], meta=meta),
            effective_message=state.get("effective_message", ""),
            retrieved=list(state.get("retrieved", {}).values()),
            tool_data=state.get("tool_data", []),
        )
