"""Hybrid retrieval: dense + sparse -> RRF -> cross-encoder rerank -> threshold -> token budget."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from app.config import Settings
from app.indexing.embeddings import DenseEmbedder, SparseEmbedder
from app.indexing.qdrant_store import QdrantStore
from app.retrieval.fusion import rrf
from app.retrieval.rerank import Reranker

RetrievalMode = Literal["dense", "sparse", "hybrid", "hybrid_rerank"]
# Passages kept from a named document when none of them clears the rerank threshold.
NAMED_DOCUMENT_MIN = 3


class RetrievedChunk(BaseModel):
    chunk_id: str
    doc_id: str
    doc_name: str
    page: int | None = None
    sheet: str | None = None
    section: str = ""
    modality: str
    text: str  # display text (no contextual header)
    image_url: str | None = None
    ocr_confidence: str | None = None
    token_count: int = 0
    score: float  # final ranking score for the chosen mode
    dense_score: float | None = None
    sparse_score: float | None = None
    rrf_score: float | None = None
    rerank_score: float | None = None


class HybridRetriever:
    def __init__(
        self,
        store: QdrantStore,
        dense: DenseEmbedder,
        sparse: SparseEmbedder,
        reranker: Reranker,
        settings: Settings,
    ) -> None:
        self.store, self.dense, self.sparse, self.reranker, self.settings = store, dense, sparse, reranker, settings

    def search(
        self, query: str, mode: RetrievalMode = "hybrid_rerank", filters: dict[str, list[str]] | None = None
    ) -> list[RetrievedChunk]:
        s = self.settings
        dense_hits = (
            []
            if mode == "sparse"
            else self.store.search_dense(self.dense.embed_query(query), s.retrieve_k_each, filters)
        )
        sparse_hits = (
            []
            if mode == "dense"
            else self.store.search_sparse(self.sparse.embed_query(query), s.retrieve_k_each, filters)
        )
        payloads = {pid: payload for pid, _, payload in dense_hits + sparse_hits}
        dense_scores = {pid: score for pid, score, _ in dense_hits}
        sparse_scores = {pid: score for pid, score, _ in sparse_hits}

        if mode in ("dense", "sparse"):
            ranked = [(pid, score) for pid, score, _ in dense_hits or sparse_hits]
        else:
            ranked = rrf([[h[0] for h in dense_hits], [h[0] for h in sparse_hits]], k=s.rrf_k)
        fused = dict(ranked) if mode.startswith("hybrid") else {}

        rerank_scores: dict[str, float] = {}
        if mode == "hybrid_rerank" and ranked:
            candidates = [pid for pid, _ in ranked[: s.rerank_candidates]]
            # Rerank on the contextual text so document and section names count.
            scores = self.reranker.rerank(query, [payloads[pid]["text"] for pid in candidates])
            rerank_scores = dict(zip(candidates, scores, strict=True))
            ordered = sorted(rerank_scores.items(), key=lambda pair: pair[1], reverse=True)
            ranked = [pair for pair in ordered if pair[1] >= s.rerank_min_score]
            # The caller already chose the document, and vague wording inside it scores low: keep its best.
            if not ranked and (filters or {}).get("doc_name"):
                ranked = ordered[:NAMED_DOCUMENT_MIN]

        results: list[RetrievedChunk] = []
        budget = s.context_token_budget
        for pid, score in ranked:
            if len(results) >= s.final_k:
                break
            p = payloads[pid]
            if p["token_count"] > budget and results:
                continue
            budget -= p["token_count"]
            results.append(
                RetrievedChunk(
                    chunk_id=pid,
                    doc_id=p["doc_id"],
                    doc_name=p["doc_name"],
                    page=p.get("page"),
                    sheet=p.get("sheet"),
                    section=" > ".join(p.get("section_path") or []),
                    modality=p["modality"],
                    text=p["display_text"],
                    image_url=f"/api/media/{p['image_path']}" if p.get("image_path") else None,
                    ocr_confidence=p.get("ocr_confidence"),
                    token_count=p["token_count"],
                    score=score,
                    dense_score=dense_scores.get(pid),
                    sparse_score=sparse_scores.get(pid),
                    rrf_score=fused.get(pid),
                    rerank_score=rerank_scores.get(pid),
                )
            )
        return results
