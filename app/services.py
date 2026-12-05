"""Composition root: builds the object graph once. Tests pass fakes for anything that needs the network."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache

from langchain_core.messages import HumanMessage, SystemMessage

from app.agent.deps import AgentDeps, ModelFactory
from app.agent.graph import AgentRunner
from app.config import Settings
from app.guardrails.phi import PhiDetector
from app.indexing.embeddings import (
    Bm25SparseEmbedder,
    DenseEmbedder,
    GeminiDenseEmbedder,
    LocalSentenceEmbedder,
    SparseEmbedder,
)
from app.indexing.qdrant_store import QdrantStore
from app.ingestion.chunking import SentenceEmbedder
from app.ingestion.pipeline import IngestionPipeline
from app.ingestion.vision import Vision
from app.llm import gemini
from app.memory.session_store import SessionStore, Turn
from app.retrieval.rerank import CrossEncoderReranker, Reranker
from app.retrieval.retriever import HybridRetriever
from app.skills import load_skill
from app.tables.store import TableStore


@dataclass
class Services:
    settings: Settings
    store: QdrantStore
    retriever: HybridRetriever
    pipeline: IngestionPipeline
    runner: AgentRunner
    sessions: SessionStore
    requires_key: bool  # False when tests inject fake models

    def warm_up(self) -> None:
        """Load the local models before the first request, so it does not pay for it."""
        self.retriever.sparse.embed_query("warm up")
        self.retriever.reranker.rerank("warm up", ["warm up"])
        self.runner.deps.phi.detect("warm up")


def _gemini_models(settings: Settings) -> ModelFactory:
    @lru_cache(maxsize=2)
    def factory(light: bool):
        name = settings.gemini_light_model if light else settings.gemini_chat_model
        return gemini.chat_model(settings, light=light), name

    return factory


def build_services(
    settings: Settings,
    *,
    llm: ModelFactory | None = None,
    dense: DenseEmbedder | None = None,
    sparse: SparseEmbedder | None = None,
    reranker: Reranker | None = None,
    sentences: SentenceEmbedder | None = None,
    vision: Vision | None = None,
) -> Services:
    # tiktoken downloads its encoding once; keep it with the other model files.
    os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(settings.model_cache_path / "tiktoken"))
    requires_key = llm is None
    llm = llm or _gemini_models(settings)
    dense = dense or GeminiDenseEmbedder(settings)
    sparse = sparse or Bm25SparseEmbedder(settings)
    vision = vision or (lambda model, prompt, png, schema: gemini.vision_json(settings, model, prompt, png, schema))
    store = QdrantStore(settings)
    phi = PhiDetector(settings)
    tables = TableStore(settings.tables_path)
    retriever = HybridRetriever(store, dense, sparse, reranker or CrossEncoderReranker(settings), settings)
    pipeline = IngestionPipeline(
        settings, store, dense, sparse, sentences or LocalSentenceEmbedder(settings), vision, phi, tables
    )
    pipeline.sync_tables()
    runner = AgentRunner(AgentDeps(settings, llm, phi, retriever, tables))

    async def summarize(summary: str, turn: Turn) -> str:
        model, name = llm(True)
        system = load_skill("summarize-memory").instructions.format(max_tokens=settings.memory_summary_max_tokens)
        user = f"Current summary: {summary or '(none)'}\nOlder turn:\nUser: {turn.user}\nAssistant: {turn.assistant}"
        reply = await runner.deps.invoke(model, [SystemMessage(system), HumanMessage(user)], name)
        return str(reply.text).strip()

    sessions = SessionStore(settings, summarize, runner.delete_thread)
    return Services(settings, store, retriever, pipeline, runner, sessions, requires_key)
