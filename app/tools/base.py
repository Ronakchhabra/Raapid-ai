"""Shared tool behaviour: a timeout, structured errors instead of exceptions, and a record of every call."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Callable

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel

from app.config import Settings
from app.llm import progress

log = logging.getLogger(__name__)

# A tool body returns (data, short summary, retrieved chunks).
ToolResult = tuple[dict, str, list]


class ToolError(Exception):
    """An expected failure whose message is safe to show the model."""


def make_tool(
    name: str,
    description: str,
    args_schema: type[BaseModel],
    body: Callable[..., ToolResult],
    settings: Settings,
    timeout_s: float | None = None,
) -> BaseTool:
    limit = timeout_s if timeout_s is not None else settings.tool_timeout_s

    async def run(**kwargs) -> tuple[str, dict]:
        started = time.perf_counter()
        chunks: list = []
        query = kwargs.get("query")
        progress.emit("step", f"Searching the documents: {query}" if query else f"Running {name}")
        try:
            data, summary, chunks = await asyncio.wait_for(asyncio.to_thread(body, **kwargs), limit)
            status, payload = "ok", {"status": "ok", **data}
        except TimeoutError:
            status, summary = "timeout", f"timed out after {limit:g}s"
            payload = {"status": status, "message": summary}
        except ToolError as exc:
            status, summary = "error", str(exc)
            payload = {"status": status, "message": summary}
        except Exception as exc:  # noqa: BLE001 - the agent carries on and the record shows the failure
            log.error("tool failed", extra={"tool": name}, exc_info=True)
            status, summary = "error", f"{type(exc).__name__} while running {name}"
            payload = {"status": status, "message": summary}
        record = {
            "tool": name,
            "args": {k: v.model_dump() if isinstance(v, BaseModel) else v for k, v in kwargs.items() if v is not None},
            "status": status,
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
            "result_summary": summary,
        }
        progress.emit("step", f"{name}: {summary}")
        artifact = {"record": record, "data": payload, "chunks": [c.model_dump() for c in chunks]}
        return json.dumps(payload), artifact

    return StructuredTool(
        name=name,
        description=description,
        args_schema=args_schema,
        coroutine=run,
        response_format="content_and_artifact",
    )
