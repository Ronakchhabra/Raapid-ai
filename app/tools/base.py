"""Shared server-side behaviour of every tool: a timeout, structured errors, and a record of each call."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable

from pydantic import BaseModel

log = logging.getLogger(__name__)

# A tool body returns (data, short summary, retrieved chunks).
ToolResult = tuple[dict, str, list]


class ToolError(Exception):
    """An expected failure whose message is safe to show the model."""


class ToolReply(BaseModel):
    """What every tool returns over MCP, as structured content."""

    record: dict
    data: dict
    chunks: list[dict] = []


async def run_tool(name: str, args: dict, work: Callable[[], Awaitable[ToolResult]], limit_s: float) -> ToolReply:
    started = time.perf_counter()
    chunks: list = []
    try:
        data, summary, chunks = await asyncio.wait_for(work(), limit_s)
        status, data = "ok", {"status": "ok", **data}
    except TimeoutError:
        status, summary = "timeout", f"timed out after {limit_s:g}s"
        data = {"status": status, "message": summary}
    except ToolError as exc:
        status, summary = "error", str(exc)
        data = {"status": status, "message": summary}
    except Exception as exc:  # noqa: BLE001 - the agent carries on and the record shows the failure
        log.error("tool failed", extra={"tool": name}, exc_info=True)
        status, summary = "error", f"{type(exc).__name__} while running {name}"
        data = {"status": status, "message": summary}
    record = {
        "tool": name,
        "args": {k: v.model_dump() if isinstance(v, BaseModel) else v for k, v in args.items() if v is not None},
        "status": status,
        "latency_ms": round((time.perf_counter() - started) * 1000, 1),
        "result_summary": summary,
    }
    return ToolReply(record=record, data=data, chunks=[c.model_dump() for c in chunks])
