"""File-type detection by content and dispatch to the per-format loaders."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from app.config import Settings
from app.ingestion.elements import LoadedDocument

SUPPORTED = ("pdf", "docx", "xlsx", "csv", "pptx", "txt", "md")
_OFFICE_ROOTS = {"word/": "docx", "xl/": "xlsx", "ppt/": "pptx"}
MAX_UNZIPPED_BYTES = 300 * 1024 * 1024  # guards against zip bombs in Office files


class IngestionError(ValueError):
    """A file that cannot be ingested. `status_code` is the HTTP status the API returns."""

    status_code = 422


class UnsupportedFileError(IngestionError):
    status_code = 415


class FileTooLargeError(IngestionError):
    status_code = 413


def sniff_file_type(data: bytes, filename: str) -> str:
    """Identify a file from its bytes; the extension only separates TXT from Markdown."""
    if data.startswith(b"%PDF-"):
        return "pdf"
    if data.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                if sum(info.file_size for info in archive.infolist()) > MAX_UNZIPPED_BYTES:
                    raise FileTooLargeError("The file expands to more than 300 MB.")
                names = archive.namelist()
        except zipfile.BadZipFile as exc:
            raise UnsupportedFileError("The file is a damaged archive.") from exc
        for prefix, file_type in _OFFICE_ROOTS.items():
            if any(n.startswith(prefix) for n in names):
                return file_type
    suffix = Path(filename).suffix.lower().lstrip(".")
    if suffix in ("txt", "md", "csv") and b"\x00" not in data:
        try:
            data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise UnsupportedFileError("Text files must be UTF-8.") from exc
        return suffix
    raise UnsupportedFileError(f"Unsupported file type. Accepted: {', '.join(SUPPORTED)}.")


def validate_upload(data: bytes, filename: str, settings: Settings) -> str:
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise FileTooLargeError(f"File exceeds the {settings.max_upload_mb} MB limit.")
    if not data:
        raise UnsupportedFileError("The file is empty.")
    return sniff_file_type(data, filename)


def load_document(data: bytes, doc_id: str, doc_name: str, file_type: str, settings: Settings) -> LoadedDocument:
    from app.ingestion.loaders import csv_file, docx, pdf, pptx, text, xlsx

    loaders = {"pdf": pdf.load, "docx": docx.load, "xlsx": xlsx.load, "csv": csv_file.load, "pptx": pptx.load}
    loader = loaders.get(file_type, text.load)
    try:
        return loader(data, doc_id, doc_name, file_type, settings)
    except IngestionError:
        raise
    except Exception as exc:
        raise IngestionError(f"Could not read this {file_type} file ({type(exc).__name__}).") from exc
