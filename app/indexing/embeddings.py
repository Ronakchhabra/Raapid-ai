"""Dense (Gemini), sparse (BM25) and local sentence embeddings."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Protocol

import numpy as np
from google.genai import types

from app.config import Settings
from app.ingestion.chunking import count_tokens
from app.llm import gemini

EMBED_BATCH_SIZE = 50


class DenseEmbedder(Protocol):
    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...
    def embed_query(self, text: str) -> list[float]: ...


@dataclass
class SparseVector:
    indices: list[int]
    values: list[float]


class SparseEmbedder(Protocol):
    def embed_documents(self, texts: list[str]) -> list[SparseVector]: ...
    def embed_query(self, text: str) -> SparseVector: ...


class GeminiDenseEmbedder:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._client = None
        self._lock = threading.Lock()

    @property
    def client(self):
        # Parallel searches run in threads. A second client would replace the first, which closes its
        # connection when it is garbage collected, while another thread may still be using it.
        with self._lock:
            if self._client is None:
                self._client = gemini.genai_client(self.settings)
        return self._client

    def _embed(self, texts: list[str], task_type: str) -> list[list[float]]:
        client = self.client
        config = types.EmbedContentConfig(task_type=task_type, output_dimensionality=self.settings.embed_dim)
        vectors: list[list[float]] = []
        for start in range(0, len(texts), EMBED_BATCH_SIZE):
            batch = texts[start : start + EMBED_BATCH_SIZE]
            response = gemini.call(
                lambda batch=batch: client.models.embed_content(
                    model=self.settings.gemini_embed_model, contents=batch, config=config
                )
            )
            vectors += [list(e.values) for e in response.embeddings]
            # The embeddings endpoint reports no usage, so input tokens are estimated locally.
            gemini.record_usage(self.settings.gemini_embed_model, sum(map(count_tokens, batch)), 0)
        return vectors

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._embed(texts, "RETRIEVAL_DOCUMENT")

    def embed_query(self, text: str) -> list[float]:
        return self._embed([text], "RETRIEVAL_QUERY")[0]


class _Lazy:
    """Load a local model on first use, once, even with concurrent callers."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._model = None
        self._lock = threading.Lock()

    def _create(self):
        raise NotImplementedError

    @property
    def model(self):
        with self._lock:
            if self._model is None:
                self._model = self._create()
        return self._model


class Bm25SparseEmbedder(_Lazy):
    def _create(self):
        from fastembed import SparseTextEmbedding

        return SparseTextEmbedding(self.settings.sparse_model, cache_dir=str(self.settings.model_cache_path))

    def embed_documents(self, texts: list[str]) -> list[SparseVector]:
        return [SparseVector(v.indices.tolist(), v.values.tolist()) for v in self.model.embed(texts)]

    def embed_query(self, text: str) -> SparseVector:
        v = next(iter(self.model.query_embed(text)))
        return SparseVector(v.indices.tolist(), v.values.tolist())


class LocalSentenceEmbedder(_Lazy):
    """Local model used only to find semantic breakpoints while chunking."""

    def _create(self):
        from fastembed import TextEmbedding

        return TextEmbedding(self.settings.semantic_chunk_model, cache_dir=str(self.settings.model_cache_path))

    def __call__(self, sentences: list[str]) -> list[np.ndarray]:
        return list(self.model.embed(sentences))
