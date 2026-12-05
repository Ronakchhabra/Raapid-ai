"""Newline-delimited JSON streaming of one chat turn.

Lines are `step` and `thought` events while the turn runs, `ping` when it is quiet, and finally exactly one
`result` or `error`. The answer is only ever sent inside `result`, after the citation checks have run.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable

from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.llm import progress
from app.llm.gemini import GeminiUnavailableError, MissingApiKeyError
from app.logging import trace_id_var

log = logging.getLogger(__name__)

PING_S = 10.0  # keeps proxies from closing a quiet connection


def _error(exc: Exception) -> dict:
    """The same status and detail the non-streaming endpoints would answer with."""
    known = isinstance(exc, GeminiUnavailableError | MissingApiKeyError)
    if not known:
        log.error("unhandled error in stream", exc_info=exc)
    return {
        "type": "error",
        "status": 503 if known else 500,
        "detail": str(exc) if known else "Internal error.",
        "trace_id": trace_id_var.get(),
    }


async def _events(work: Callable[[], Awaitable[BaseModel]]) -> AsyncIterator[str]:
    queue: asyncio.Queue[dict] = asyncio.Queue()

    async def run() -> None:
        progress.set_sink(queue.put_nowait)  # set inside the task, so only this turn sees it
        try:
            reply = await work()
            queue.put_nowait({"type": "result", "data": reply.model_dump(mode="json")})
        except Exception as exc:  # noqa: BLE001 - the status line is already sent; report in the stream
            queue.put_nowait(_error(exc))

    task = asyncio.create_task(run())
    try:
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), PING_S)
            except TimeoutError:
                event = {"type": "ping"}
            yield json.dumps(event) + "\n"
            if event["type"] in ("result", "error"):
                break
    finally:
        task.cancel()  # a client that left must not keep spending tokens


def ndjson(work: Callable[[], Awaitable[BaseModel]]) -> StreamingResponse:
    # no-transform stops the Next.js proxy from compressing, which would hold lines back.
    headers = {"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"}
    return StreamingResponse(_events(work), media_type="application/x-ndjson", headers=headers)
