"""Document upload, status, deletion and the extracted images."""

from __future__ import annotations

import re

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse

from app.api.access import Permission
from app.api.deps import AnyServices, GeminiServices, require
from app.ingestion.loaders import IngestionError
from app.schemas.api import UploadResult
from app.schemas.ingestion import DocumentRecord, JobStatus

router = APIRouter(prefix="/api", tags=["documents"])
MAX_FILES = 20


@router.post(
    "/documents",
    status_code=202,
    response_model=list[UploadResult],
    dependencies=[Depends(require(Permission.UPLOAD))],
)
def upload(files: list[UploadFile], background: BackgroundTasks, services: GeminiServices) -> list[UploadResult]:
    if len(files) > MAX_FILES:
        raise HTTPException(413, f"Upload at most {MAX_FILES} files at once.")
    limit = services.settings.max_upload_mb * 1024 * 1024
    results, errors = [], []
    for item in files:
        name = item.filename or "upload"
        try:
            # Read one byte past the limit: enough to reject without loading an arbitrarily large file.
            record, needed = services.pipeline.register(item.file.read(limit + 1), name)
        except IngestionError as exc:
            errors.append(exc)
            results.append(UploadResult(doc_id=None, name=name, job_status=JobStatus.FAILED, error=str(exc)))
            continue
        if needed:
            background.add_task(services.pipeline.process, record.doc_id)
        results.append(UploadResult(doc_id=record.doc_id, name=record.name, job_status=record.status))
    if errors and len(errors) == len(files):  # nothing accepted: answer with the matching HTTP status
        raise HTTPException(errors[0].status_code, str(errors[0]))
    return results


@router.get("/documents", response_model=list[DocumentRecord])
def list_documents(services: AnyServices) -> list[DocumentRecord]:
    return services.pipeline.registry.all()


@router.get("/documents/{doc_id}", response_model=DocumentRecord)
def get_document(doc_id: str, services: AnyServices) -> DocumentRecord:
    if record := services.pipeline.registry.get(doc_id):
        return record
    raise HTTPException(404, "No such document.")


@router.delete("/documents/{doc_id}", status_code=204, dependencies=[Depends(require(Permission.DELETE))])
def delete_document(doc_id: str, services: AnyServices) -> Response:
    if not services.pipeline.delete(doc_id):
        raise HTTPException(404, "No such document.")
    return Response(status_code=204)


@router.get("/media/{doc_id}/{filename}")
def media(doc_id: str, filename: str, services: AnyServices) -> FileResponse:
    # Strict patterns rule out path traversal.
    if not re.fullmatch(r"[0-9a-f]{16}", doc_id) or not re.fullmatch(r"[0-9a-f]{16}\.png", filename):
        raise HTTPException(404, "No such image.")
    path = services.settings.media_path / doc_id / filename
    if not path.is_file():
        raise HTTPException(404, "No such image.")
    return FileResponse(path, media_type="image/png")
