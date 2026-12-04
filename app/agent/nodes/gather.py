"""Evidence gathering: the tool-calling agent, labelling of results, and the evidence grade."""

from __future__ import annotations

import json
import uuid

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool

from app.agent.deps import AgentDeps
from app.agent.nodes.guard import StandaloneQuery
from app.agent.state import AgentState
from app.prompts import load_prompt

SEARCH = "search_documents"


def location(chunk: dict) -> str:
    if chunk.get("sheet"):
        return f"sheet {chunk['sheet']}"
    if chunk.get("page"):
        return f"{'slide' if chunk['doc_name'].endswith('.pptx') else 'page'} {chunk['page']}"
    return chunk.get("section") or ""


def forced_search(query: str) -> AIMessage:
    call = {"name": SEARCH, "args": {"query": query}, "id": f"search-{uuid.uuid4().hex[:8]}", "type": "tool_call"}
    return AIMessage(content="", tool_calls=[call])


def make_agent(deps: AgentDeps, tools: list[BaseTool]):
    async def agent(state: AgentState) -> dict:
        history = state.get("messages", [])
        new = [] if history else [SystemMessage(load_prompt("agent")), HumanMessage(state["standalone_query"])]
        force = state.get("force_search", True)
        model, name = deps.llm(False)
        bound = model.bind_tools(tools, tool_choice=SEARCH if force else None)
        reply = await deps.invoke(bound, [*history, *new], name)
        # Grounding guarantee: the first step always searches the corpus, whatever the model returned.
        if force and not any(c["name"] == SEARCH for c in reply.tool_calls):
            reply = forced_search(state["standalone_query"])
        return {"messages": [*new, reply], "force_search": False, "iterations": state.get("iterations", 0) + 1}

    return agent


def collect(state: AgentState) -> dict:
    """Record the latest tool results and give every retrieved chunk a stable citation label."""
    fresh: list[ToolMessage] = []
    for message in reversed(state["messages"]):
        if not isinstance(message, ToolMessage):
            break
        fresh.insert(0, message)
    retrieved = dict(state.get("retrieved", {}))
    labels = {chunk["chunk_id"]: label for label, chunk in retrieved.items()}
    records, data, replaced = list(state.get("tool_calls", [])), list(state.get("tool_data", [])), []
    for message in fresh:
        artifact = message.artifact
        if not artifact:  # rejected before the tool ran, e.g. invalid arguments
            summary = "the tool call was rejected (invalid arguments or unknown tool)"
            records.append(
                {
                    "tool": message.name or "unknown",
                    "args": {},
                    "status": "error",
                    "latency_ms": 0.0,
                    "result_summary": summary,
                }
            )
            continue
        records.append(artifact["record"])
        payload = artifact["data"]
        if message.name == SEARCH and payload["status"] == "ok":
            results = []
            for chunk in artifact["chunks"]:
                label = labels.get(chunk["chunk_id"])
                if label is None:
                    label = f"C{len(retrieved) + 1}"
                    labels[chunk["chunk_id"]], retrieved[label] = label, chunk
                results.append(
                    {"label": label, "source": chunk["doc_name"], "location": location(chunk), "text": chunk["text"]}
                )
            payload = {"status": "ok", "results": results}
        else:
            data.append({"tool": message.name, "data": payload})
        replaced.append(message.model_copy(update={"content": f"<tool_data>\n{json.dumps(payload)}\n</tool_data>"}))
    return {"messages": replaced, "retrieved": retrieved, "tool_calls": records, "tool_data": data}


def make_rewrite(deps: AgentDeps):
    async def rewrite(state: AgentState) -> dict:
        """One corrective attempt when the first searches found nothing."""
        prompt = [SystemMessage(load_prompt("rewrite")), HumanMessage(state["standalone_query"])]
        parsed, _, _ = await deps.structured(StandaloneQuery, prompt, light=True)
        query = parsed.standalone_query.strip() if parsed else state["standalone_query"]
        return {
            "standalone_query": query,
            "rewrite_used": True,
            "force_search": True,
            "messages": [HumanMessage(query)],
        }

    return rewrite


def route_agent(state: AgentState) -> str:
    return "tools" if getattr(state["messages"][-1], "tool_calls", None) else "grade"


def make_routes(deps: AgentDeps):
    def after_collect(state: AgentState) -> str:
        return "agent" if state["iterations"] < deps.settings.max_tool_iterations else "grade"

    def after_grade(state: AgentState) -> str:
        if state.get("retrieved"):
            return "generate"
        return "refuse" if state.get("rewrite_used") else "rewrite"

    return after_collect, after_grade
