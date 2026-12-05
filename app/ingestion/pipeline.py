"""One ingestion pipeline for every format: stages, job status and idempotency by content hash."""

from __future__ import annotations

import hashlib
import logging
import re
import shutil
import threading
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from pydantic import TypeAdapter

from app.config import Settings
from app.guardrails.phi import PhiDetector
from app.indexing.embeddings import DenseEmbedder, SparseEmbedder
from app.indexing.qdrant_store import QdrantStore
from app.ingestion.chunking import SentenceEmbedder, chunk_elements
from app.ingestion.images import caption_images
from app.ingestion.loaders import IngestionError, load_document, validate_upload
from app.ingestion.ocr import ocr_pages
from app.ingestion.vision import Vision
from app.schemas.ingestion import TERMINAL_STATUSES, DocumentRecord, JobStatus
from app.tables.reader import SPREADSHEET_TYPES, read_tables
from app.tables.store import TableStore

log = logging.getLogger(__name__)
_REGISTRY = TypeAdapter(dict[str, DocumentRecord])


def safe_name(filename: str) -> str:
    """Strip any path and unusual characters from a client-supplied file name."""
    name = Path(filename.replace("\\", "/")).name
    name = re.sub(r"[^\w.\- ()]+", "_", name).strip(". ")
    return name[:150] or "upload"


class Registry:
    """The document list, persisted as data/registry.json."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.RLock()
        self._docs = _REGISTRY.validate_json(path.read_bytes()) if path.exists() else {}
        # A job that was running when the process stopped will never finish.
        for doc in self._docs.values():
            if doc.status not in TERMINAL_STATUSES:
                doc.status, doc.error = JobStatus.FAILED, "interrupted by a restart; upload the file again"

    def get(self, doc_id: str) -> DocumentRecord | None:
        with self._lock:
            return self._docs.get(doc_id)

    def all(self) -> list[DocumentRecord]:
        with self._lock:
            return sorted(self._docs.values(), key=lambda d: d.name)

    def put(self, record: DocumentRecord) -> None:
        with self._lock:
            self._docs[record.doc_id] = record
            self._save()

    def remove(self, doc_id: str) -> None:
        with self._lock:
            self._docs.pop(doc_id, None)
            self._save()

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(".tmp")
        temp.write_bytes(_REGISTRY.dump_json(self._docs, indent=2))
        temp.replace(self.path)


class IngestionPipeline:
    def __init__(
        self,
        settings: Settings,
        store: QdrantStore,
        dense: DenseEmbedder,
        sparse: SparseEmbedder,
        sentences: SentenceEmbedder,
        vision: Vision,
        phi: PhiDetector,
        tables: TableStore,
    ) -> None:
        self.settings, self.store, self.dense, self.sparse = settings, store, dense, sparse
        self.sentences, self.vision, self.phi, self.tables = sentences, vision, phi, tables
        self.registry = Registry(settings.registry_path)
        self._job_lock = threading.Lock()  # one document at a time keeps API usage within rate limits

    def _upload_dir(self, doc_id: str) -> Path:
        return self.settings.data_path / "uploads" / doc_id

    def register(self, data: bytes, filename: str) -> tuple[DocumentRecord, bool]:
        """Validate and store an upload. Returns (record, needs_processing)."""
        name = safe_name(filename)
        file_type = validate_upload(data, name, self.settings)
        content_hash = hashlib.sha256(data).hexdigest()
        doc_id = content_hash[:16]
        existing = self.registry.get(doc_id)
        if existing and (existing.status == JobStatus.READY or existing.status not in TERMINAL_STATUSES):
            return existing, False
        folder = self._upload_dir(doc_id)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(data)
        record = DocumentRecord(
            doc_id=doc_id, name=name, file_type=file_type, content_hash=content_hash, size_bytes=len(data)
        )
        self.registry.put(record)
        return record, True

    def process(self, doc_id: str) -> DocumentRecord:
        """Run all stages. Failures are recorded on the document rather than raised."""
        record = self.registry.get(doc_id)
        if record is None:
            raise KeyError(doc_id)
        with self._job_lock:
            try:
                self._run(record)
            except IngestionError as exc:
                self._fail(record, str(exc))
            except Exception as exc:
                log.error("ingestion failed", extra={"doc_id": doc_id}, exc_info=True)
                self._fail(record, f"{type(exc).__name__}: ingestion failed during '{record.status}'")
        return record

    def _fail(self, record: DocumentRecord, message: str) -> None:
        record.status, record.error = JobStatus.FAILED, message
        self.registry.put(record)

    @contextmanager
    def _stage(self, record: DocumentRecord, status: JobStatus):
        record.status = status
        self.registry.put(record)
        started = time.perf_counter()
        yield
        record.timings_ms[status.value] = round((time.perf_counter() - started) * 1000, 1)

    def _run(self, record: DocumentRecord) -> None:
        record.error, record.warnings, record.timings_ms = None, [], {}
        data = (self._upload_dir(record.doc_id) / record.name).read_bytes()
        ids = (record.doc_id, record.name, record.file_type)
        with self._stage(record, JobStatus.EXTRACTING):
            loaded = load_document(data, *ids, self.settings)
        with self._stage(record, JobStatus.OCR):
            ocr, warnings = ocr_pages(loaded.ocr_pages, *ids, self.vision, self.settings)
            record.warnings += warnings
        with self._stage(record, JobStatus.CAPTIONING):
            images, warnings = caption_images(loaded.images, *ids, self.vision, self.settings)
            record.warnings += warnings
        with self._stage(record, JobStatus.CHUNKING):
            elements = sorted(loaded.elements + ocr + images, key=lambda e: e.page or 0)
            chunks = chunk_elements(elements, self.sentences, self.settings)
            if not chunks:
                raise IngestionError("No readable content was found. " + "; ".join(record.warnings))
        with self._stage(record, JobStatus.EMBEDDING):
            texts = [c.embed_text for c in chunks]
            dense, sparse = self.dense.embed_documents(texts), self.sparse.embed_documents(texts)
            ingested_at = datetime.now(UTC).isoformat(timespec="seconds")
            # Only PHI entity types are stored, never the matched values.
            extra = [
                {"phi_entities": self.phi.entity_types(c.display_text), "ingested_at": ingested_at} for c in chunks
            ]
            self.store.delete_doc(record.doc_id)
            self.store.upsert(chunks, dense, sparse, record.content_hash, extra)
        record.counts = {
            "chunks": len(chunks),
            "tables": sum(c.modality == "table" for c in chunks),
            "images": len(images),
            "ocr_pages": len(ocr),
        }
        if record.file_type in SPREADSHEET_TYPES:
            record.counts["sql_tables"] = self._load_tables(record, data)
        record.ingested_at = ingested_at
        record.status = JobStatus.READY_WITH_WARNINGS if record.warnings else JobStatus.READY
        self.registry.put(record)
        log.info(
            "document ingested", extra={"doc_id": record.doc_id, **record.counts, "warnings": len(record.warnings)}
        )

    def _load_tables(self, record: DocumentRecord, data: bytes) -> int:
        return self.tables.replace(record.doc_id, record.name, read_tables(data, record.file_type))

    def sync_tables(self) -> None:
        """Load spreadsheets that were ingested before they had SQL tables. Local work only."""
        loaded = {t.doc_id for t in self.tables.catalog()}
        for record in self.registry.all():
            source = self._upload_dir(record.doc_id) / record.name
            ready = record.status in (JobStatus.READY, JobStatus.READY_WITH_WARNINGS)
            if ready and record.file_type in SPREADSHEET_TYPES and record.doc_id not in loaded and source.is_file():
                try:
                    record.counts["sql_tables"] = self._load_tables(record, source.read_bytes())
                    self.registry.put(record)
                except Exception:
                    log.warning("could not load tables", extra={"doc_id": record.doc_id}, exc_info=True)

    def ingest_path(self, path: Path) -> DocumentRecord:
        record, needed = self.register(path.read_bytes(), path.name)
        return self.process(record.doc_id) if needed else record

    def delete(self, doc_id: str) -> bool:
        if self.registry.get(doc_id) is None:
            return False
        with self._job_lock:
            self.store.delete_doc(doc_id)
            self.tables.drop(doc_id)
            for folder in (self.settings.media_path / doc_id, self._upload_dir(doc_id)):
                shutil.rmtree(folder, ignore_errors=True)
            self.registry.remove(doc_id)
        return True
