"""Download the local models once (no login needed) and run each on one input to prove it loads."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastembed import SparseTextEmbedding, TextEmbedding  # noqa: E402
from fastembed.rerank.cross_encoder import TextCrossEncoder  # noqa: E402

from app.config import get_settings  # noqa: E402


def main() -> None:
    settings = get_settings()
    cache = str(settings.model_cache_path)
    print("model cache:", cache)

    sparse = SparseTextEmbedding(settings.sparse_model, cache_dir=cache)
    print(f"ok  sparse    {settings.sparse_model}: {len(next(iter(sparse.embed(['heart failure']))).indices)} terms")

    semantic = TextEmbedding(settings.semantic_chunk_model, cache_dir=cache)
    print(f"ok  semantic  {settings.semantic_chunk_model}: dim {len(next(iter(semantic.embed(['heart failure']))))}")

    reranker = TextCrossEncoder(settings.rerank_model, cache_dir=cache)
    scores = list(reranker.rerank("BNP at discharge", ["BNP was 610 pg/mL at discharge.", "The sky is blue."]))
    print(f"ok  reranker  {settings.rerank_model}: relevant {scores[0]:.2f} vs irrelevant {scores[1]:.2f}")


if __name__ == "__main__":
    main()
