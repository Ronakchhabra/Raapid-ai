"""Qdrant collection with named dense and sparse vectors, embedded (a folder) or server (QDRANT_URL)."""

from __future__ import annotations

import threading
import uuid
from dataclasses import asdict

from qdrant_client import QdrantClient, models

from app.config import Settings
from app.indexing.embeddings import SparseVector
from app.ingestion.chunking import Chunk

_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "raapid-clinical-rag")
_INDEXED_FIELDS = ("doc_id", "doc_name", "modality", "file_type")

Hit = tuple[str, float, dict]  # (point id, score, payload)


class StoreLockedError(RuntimeError):
    pass


def point_id(content_hash: str, chunk_index: int) -> str:
    return str(uuid.uuid5(_NAMESPACE, f"{content_hash}:{chunk_index}"))


def _filter(filters: dict[str, list[str]] | None) -> models.Filter | None:
    must = [
        models.FieldCondition(key=key, match=models.MatchAny(any=values))
        for key, values in (filters or {}).items()
        if values
    ]
    return models.Filter(must=must) if must else None


class QdrantStore:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.collection = settings.qdrant_collection
        self.dim = settings.embed_dim
        # The embedded client is not thread-safe; ingestion and queries run on different threads.
        self._lock = threading.RLock()
        self.is_server = bool(settings.qdrant_url.strip())
        if self.is_server:
            self.client = QdrantClient(url=settings.qdrant_url.strip())
        else:
            settings.qdrant_dir.mkdir(parents=True, exist_ok=True)
            try:
                self.client = QdrantClient(path=str(settings.qdrant_dir))
            except RuntimeError as exc:
                raise StoreLockedError(
                    f"Cannot open {settings.qdrant_dir}: another process has data/qdrant open. "
                    "Stop the other API or CLI process, or set QDRANT_URL to use a Qdrant server."
                ) from exc
        self._ensure_collection()

    def _ensure_collection(self) -> None:
        if self.client.collection_exists(self.collection):
            size = self.client.get_collection(self.collection).config.params.vectors["dense"].size
            if size != self.dim:
                raise RuntimeError(
                    f"The collection holds {size}-dim vectors but EMBED_DIM={self.dim}. "
                    "Run `make purge`, then re-ingest."
                )
            return
        self.client.create_collection(
            self.collection,
            vectors_config={"dense": models.VectorParams(size=self.dim, distance=models.Distance.COSINE)},
            sparse_vectors_config={"sparse": models.SparseVectorParams(modifier=models.Modifier.IDF)},
            **self._index_config(),
        )
        if self.is_server:  # embedded mode ignores payload indexes
            for name in _INDEXED_FIELDS:
                self.client.create_payload_index(self.collection, name, models.PayloadSchemaType.KEYWORD)

    def _index_config(self) -> dict:
        """HNSW settings for a server. Embedded mode has no graph index, so it gets none."""
        if not self.is_server:
            return {}
        s = self.settings
        return {
            "hnsw_config": models.HnswConfigDiff(
                m=s.qdrant_hnsw_m,
                ef_construct=s.qdrant_hnsw_ef_construct,
                full_scan_threshold=s.qdrant_hnsw_threshold_kb,
            ),
            "optimizers_config": models.OptimizersConfigDiff(indexing_threshold=s.qdrant_hnsw_threshold_kb),
        }

    def upsert(
        self,
        chunks: list[Chunk],
        dense: list[list[float]],
        sparse: list[SparseVector],
        content_hash: str,
        extra: list[dict],
    ) -> None:
        points = []
        for chunk, vector, bm25, more in zip(chunks, dense, sparse, extra, strict=True):
            payload = asdict(chunk)
            payload["text"] = payload.pop("embed_text")
            payload.update(more, content_hash=content_hash)
            vectors = {"dense": vector, "sparse": models.SparseVector(indices=bm25.indices, values=bm25.values)}
            points.append(
                models.PointStruct(id=point_id(content_hash, chunk.chunk_index), vector=vectors, payload=payload)
            )
        if points:
            with self._lock:
                self.client.upsert(self.collection, points)

    def _query(self, vector, using: str, limit: int, filters) -> list[Hit]:
        with self._lock:
            response = self.client.query_points(
                self.collection,
                query=vector,
                using=using,
                limit=limit,
                query_filter=_filter(filters),
                search_params=models.SearchParams(hnsw_ef=self.settings.qdrant_hnsw_ef_search)
                if self.is_server and using == "dense"
                else None,
                with_payload=True,
            )
        return [(str(p.id), float(p.score), p.payload) for p in response.points]

    def search_dense(self, vector: list[float], limit: int, filters=None) -> list[Hit]:
        return self._query(vector, "dense", limit, filters)

    def search_sparse(self, vector: SparseVector, limit: int, filters=None) -> list[Hit]:
        if not vector.indices:
            return []
        query = models.SparseVector(indices=vector.indices, values=vector.values)
        return self._query(query, "sparse", limit, filters)

    def delete_doc(self, doc_id: str) -> None:
        with self._lock:
            self.client.delete(self.collection, models.FilterSelector(filter=_filter({"doc_id": [doc_id]})))

    def count(self) -> int:
        with self._lock:
            return self.client.count(self.collection).count

    def doc_count(self) -> int:
        seen: set[str] = set()
        offset = None
        with self._lock:
            while True:
                points, offset = self.client.scroll(self.collection, limit=256, offset=offset, with_payload=["doc_id"])
                seen |= {p.payload["doc_id"] for p in points}
                if offset is None:
                    return len(seen)

    def close(self) -> None:
        with self._lock:
            self.client.close()
