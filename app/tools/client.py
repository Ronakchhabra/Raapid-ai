"""The agent's side of MCP: open a session, discover the tools, report each call to the live view."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from langchain_core.tools import BaseTool
from langchain_mcp_adapters.interceptors import MCPToolCallRequest
from langchain_mcp_adapters.tools import load_mcp_tools
from mcp.server.fastmcp import FastMCP
from mcp.shared.memory import create_connected_server_and_client_session

from app.llm import progress


async def _announce(request: MCPToolCallRequest, handler):
    query = request.args.get("query")
    searching = request.name == "search_documents"
    progress.emit("step", f"Searching the documents: {query}" if searching else f"Running {request.name}")
    result = await handler(request)
    record = (result.structuredContent or {}).get("record", {})
    progress.emit("step", f"{request.name}: {record.get('result_summary', 'rejected')}")
    return result


async def with_tools[T](server: FastMCP, work: Callable[[list[BaseTool]], Awaitable[T]]) -> T:
    """Run `work` with the server's tools, connected over MCP's in-memory transport."""
    async with create_connected_server_and_client_session(server) as session:
        tools = await load_mcp_tools(session, tool_interceptors=[_announce], server_name=server.name)
        try:
            return await work(tools)
        except Exception as exc:  # re-raised outside, where the session's task group cannot wrap it
            failure = exc
    raise failure
