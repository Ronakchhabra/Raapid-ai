"""What the graph nodes need, plus the two ways they call a model."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from langchain_core.language_models.chat_models import BaseChatModel
from pydantic import BaseModel

from app.config import Settings
from app.guardrails.phi import PhiDetector
from app.llm import gemini, progress
from app.retrieval.retriever import HybridRetriever
from app.tables.store import TableStore

# light -> (model, model id). A factory so tests can inject fakes and the key is only needed at call time.
ModelFactory = Callable[[bool], tuple[BaseChatModel, str]]


@dataclass
class AgentDeps:
    settings: Settings
    llm: ModelFactory
    phi: PhiDetector
    retriever: HybridRetriever
    tables: TableStore | None = None

    async def invoke(self, runnable, messages: list, model_name: str):
        reply = await gemini.acall(lambda: runnable.ainvoke(messages, config=progress.model_config()))
        gemini.record_message_usage(model_name, reply["raw"] if isinstance(reply, dict) else reply)
        return reply

    async def structured[T: BaseModel](
        self, schema: type[T], messages: list, *, light: bool = False
    ) -> tuple[T | None, str, str | None]:
        """Schema-enforced call. Returns (parsed or None, raw text, parse error or None)."""
        model, name = self.llm(light)
        runnable = model.with_structured_output(schema, method="json_schema", include_raw=True)
        reply = await self.invoke(runnable, messages, name)
        error = reply.get("parsing_error")
        if reply.get("parsed") is None and error is None:
            error = ValueError("the model returned no output")
        message = f"{type(error).__name__}: {str(error)[:600]}" if error else None
        return reply.get("parsed"), str(reply["raw"].text), message
