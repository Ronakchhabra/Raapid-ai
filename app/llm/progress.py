"""Live progress of one turn: pipeline steps and the model's thought summaries, for the streaming chat API.

Nothing here is logged. Events go only to the sink of the request that asked for them; with no sink, emitting
does nothing. A context variable carries the sink into graph nodes, tool tasks and model callbacks.
"""

from __future__ import annotations

from collections.abc import Callable
from contextvars import ContextVar
from typing import Any

from langchain_core.callbacks import AsyncCallbackHandler

Sink = Callable[[dict], None]

_sink: ContextVar[Sink | None] = ContextVar("progress_sink", default=None)


def set_sink(sink: Sink) -> None:
    _sink.set(sink)


def emit(kind: str, text: str) -> None:
    sink = _sink.get()
    if sink is not None and text.strip():
        sink({"type": kind, "text": text.strip()})


def thought_texts(content: Any) -> list[str]:
    """The thought summaries inside one streamed message chunk."""
    blocks = content if isinstance(content, list) else []
    return [b["thinking"] for b in blocks if isinstance(b, dict) and b.get("type") == "thinking" and b.get("thinking")]


class _Thoughts(AsyncCallbackHandler):
    async def on_llm_new_token(self, token: str, *, chunk: Any = None, **kwargs: Any) -> None:
        message = getattr(chunk, "message", None)
        for text in thought_texts(getattr(message, "content", None)):
            emit("thought", text)


def model_config() -> dict | None:
    """Runnable config that forwards thoughts, or None when nobody is listening."""
    return {"callbacks": [_Thoughts()]} if _sink.get() is not None else None
