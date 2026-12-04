"""Offline stand-ins for Gemini and the local models, so `make test` needs no key and no network."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

import numpy as np
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda
from pydantic import BaseModel, Field

from app.ingestion.images import CaptionResult
from app.ingestion.ocr import OcrResult


def tool_call(name: str, args: dict, call_id: str = "call-1") -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id, "type": "tool_call"}])


class FakeChatModel(BaseChatModel):
    """Replays a script in order.

    Items: AIMessage, str (e.g. valid or broken JSON), an Exception, or a callable(messages) returning one.
    """

    script: list[Any] = Field(default_factory=list)
    calls: list[dict] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "fake-chat"

    def _next(self, messages: Any, **info: Any) -> AIMessage:
        self.calls.append({"messages": messages, **info})
        if not self.script:
            raise AssertionError("FakeChatModel script exhausted")
        item = self.script.pop(0)
        if callable(item) and not isinstance(item, BaseException):
            item = item(messages)
        if isinstance(item, BaseException):
            raise item
        return AIMessage(content=item) if isinstance(item, str) else item

    def _generate(self, messages: list[BaseMessage], stop=None, run_manager=None, **kwargs) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=self._next(messages, **kwargs))])

    def bind_tools(self, tools, *, tool_choice=None, **kwargs):
        names = [getattr(t, "name", str(t)) for t in tools]
        return RunnableLambda(lambda messages: self._next(messages, tools=names, tool_choice=tool_choice))

    def with_structured_output(self, schema: type[BaseModel], *, include_raw: bool = False, **kwargs):
        def run(messages):
            raw = self._next(messages, schema=schema.__name__)
            try:
                parsed, error = schema.model_validate_json(raw.content), None
            except ValueError as exc:
                if not include_raw:
                    raise
                parsed, error = None, exc
            return {"raw": raw, "parsed": parsed, "parsing_error": error} if include_raw else parsed

        return RunnableLambda(run)


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9.]+", text.lower())


class FakeDenseEmbedder:
    """Deterministic hashed bag-of-words -> unit vector. Texts sharing words get similar vectors."""

    def __init__(self, dim: int = 768) -> None:
        self.dim = dim

    def _embed(self, text: str) -> list[float]:
        vec = np.zeros(self.dim)
        for token in _tokens(text) or ["<empty>"]:
            digest = hashlib.sha256(token.encode()).digest()
            vec[int.from_bytes(digest[:4], "big") % self.dim] += 1.0
        return (vec / np.linalg.norm(vec)).tolist()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)


class FakeReranker:
    """Score = share of query tokens present in the document (0..1)."""

    def rerank(self, query: str, documents: list[str]) -> list[float]:
        q = set(_tokens(query))
        return [len(q & set(_tokens(d))) / max(len(q), 1) for d in documents]


def done() -> AIMessage:
    return AIMessage(content="DONE")


def documents_in(messages: list) -> list[tuple[str, str]]:
    """(label, text) of every document block in a generation request."""
    request = str(messages[1].content)
    return re.findall(r'<document id="(C\d+)"[^>]*>\n(.*?)\n</document>', request, re.S)


def grounded_draft(status: str = "answered", **overrides):
    """A scripted reply that quotes the first retrieved document, so it passes verification."""

    def reply(messages: list) -> str:
        label, text = documents_in(messages)[0]
        quote = text.split("\n")[0][:60]
        draft = {
            "status": status,
            "answer_markdown": f"The document states this [{label}].",
            "claims": [{"statement": "The document states this.", "citation_ids": [label], "support_quote": quote}],
            "suggested_codes": [],
            "missing_information": [],
            "self_confidence": "high",
            "refusal_reason": None,
        }
        return json.dumps({**draft, **overrides})

    return reply


def fake_sentence_embedder(sentences: list[str]) -> list[np.ndarray]:
    embedder = FakeDenseEmbedder(64)
    return [np.array(v) for v in embedder.embed_documents(sentences)]


class FakeVision:
    """Stands in for Gemini OCR and captioning; counts calls and can be told to fail."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.fail = False

    def __call__(self, model: str, prompt: str, png: bytes, schema):
        self.calls.append(schema.__name__)
        if self.fail:
            raise RuntimeError("vision unavailable")
        if schema is OcrResult:
            return OcrResult(markdown="SpO2 at discharge 91% on 2 L/min nasal cannula.", confidence="high")
        context = prompt.split("Surrounding context from the document:")[-1].strip()
        return CaptionResult(summary=f"Figure from the document. {context[:300]}", figure_type="chart")
