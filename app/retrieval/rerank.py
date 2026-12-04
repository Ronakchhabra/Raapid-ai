"""Local cross-encoder reranker. Raw logits are squashed with a sigmoid so scores lie in 0..1."""

from __future__ import annotations

import math
import threading
from typing import Protocol

from app.config import Settings


class Reranker(Protocol):
    def rerank(self, query: str, documents: list[str]) -> list[float]: ...


def sigmoid(x: float) -> float:
    return 1 / (1 + math.exp(-max(min(x, 60.0), -60.0)))


class CrossEncoderReranker:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._model = None
        self._lock = threading.Lock()

    def rerank(self, query: str, documents: list[str]) -> list[float]:
        with self._lock:  # one inference at a time: ONNX already uses every core
            if self._model is None:
                from fastembed.rerank.cross_encoder import TextCrossEncoder

                self._model = TextCrossEncoder(
                    self.settings.rerank_model, cache_dir=str(self.settings.model_cache_path)
                )
            return [sigmoid(s) for s in self._model.rerank(query, documents, batch_size=8)]
