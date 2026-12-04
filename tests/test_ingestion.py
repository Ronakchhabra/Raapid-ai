"""Loaders, file validation, chunking rules and the ingestion pipeline."""

from __future__ import annotations

import io
import zipfile

import pytest

from app.ingestion.chunking import chunk_elements, count_tokens, split_table
from app.ingestion.elements import Element, ElementType
from app.ingestion.loaders import FileTooLargeError, UnsupportedFileError, load_document, validate_upload
from app.ingestion.pipeline import safe_name
from app.schemas.ingestion import JobStatus
from tests.conftest import SAMPLES
from tests.fakes import fake_sentence_embedder


def load(prefix: str, settings):
    path = next(SAMPLES.glob(f"{prefix}*"))
    file_type = validate_upload(path.read_bytes(), path.name, settings)
    return load_document(path.read_bytes(), "d" * 16, path.name, file_type, settings)


def kinds(loaded) -> set[ElementType]:
    return {e.type for e in loaded.elements}


def test_discharge_pdf_has_tables_figure_and_routes_scan_to_ocr(offline_settings):
    loaded = load("01_", offline_settings)
    assert {ElementType.TABLE, ElementType.HEADING, ElementType.TEXT} <= kinds(loaded)
    assert len(loaded.images) == 1  # the BNP chart; the full-page scan is read by OCR instead
    assert loaded.ocr_pages[-1].page == 4
    assert not any("SYNTHETIC TEST DATA" in e.text for e in loaded.elements)  # running footer removed


def test_scanned_note_is_only_ocr(offline_settings):
    loaded = load("02_", offline_settings)
    assert not loaded.elements and not loaded.images and [p.page for p in loaded.ocr_pages] == [1]


def test_guideline_pdf_keeps_section_headings(offline_settings):
    loaded = load("03_", offline_settings)
    assert not loaded.ocr_pages
    assert any(e.section_path and "MEAT" in e.section_path[-1] for e in loaded.elements)


def test_docx_clinic_note(offline_settings):
    loaded = load("04_", offline_settings)
    assert {ElementType.TABLE, ElementType.HEADING} <= kinds(loaded)
    assert len(loaded.images) == 2 and loaded.images[0].context.startswith("Caption: Figure 1")


def test_docx_policy_keeps_numbered_criteria(offline_settings):
    loaded = load("05_", offline_settings)
    assert any(e.text.startswith("2. The member is treated with insulin") for e in loaded.elements)


def test_xlsx_sheets_image_and_native_chart(offline_settings):
    loaded = load("06_", offline_settings)
    assert {e.sheet for e in loaded.elements} == {"Lab_Results", "HbA1c_Trend", "ICD10_Reference", "Medications"}
    assert len(loaded.images) == 1
    assert any("Native spreadsheet chart" in e.text and e.sheet == "HbA1c_Trend" for e in loaded.elements)


def test_xlsx_row_groups_repeat_the_header(offline_settings):
    small = offline_settings.model_copy(update={"xlsx_rows_per_chunk": 5})
    tables = [e for e in load("06_", small).elements if e.sheet == "ICD10_Reference" and e.type == ElementType.TABLE]
    assert len(tables) == 3 and all(t.text.startswith("| ICD-10-CM |") for t in tables)


def test_pptx_notes_tables_and_pictures(offline_settings):
    loaded = load("07_", offline_settings)
    assert {ElementType.NOTES, ElementType.TABLE} <= kinds(loaded) and len(loaded.images) == 2


@pytest.mark.parametrize("data,name", [(b"MZ\x90\x00binary", "run.exe"), (b"", "empty.txt"), (b"\x00\x01", "x.txt")])
def test_unsupported_files_are_rejected(offline_settings, data, name):
    with pytest.raises(UnsupportedFileError):
        validate_upload(data, name, offline_settings)


def test_type_comes_from_content_not_extension(offline_settings):
    pdf = next(SAMPLES.glob("03_*")).read_bytes()
    assert validate_upload(pdf, "renamed.docx", offline_settings) == "pdf"
    plain_zip = io.BytesIO()
    with zipfile.ZipFile(plain_zip, "w") as archive:
        archive.writestr("a.txt", "x")
    with pytest.raises(UnsupportedFileError):
        validate_upload(plain_zip.getvalue(), "a.docx", offline_settings)


def test_oversized_file_is_rejected(offline_settings):
    tiny = offline_settings.model_copy(update={"max_upload_mb": 0})
    with pytest.raises(FileTooLargeError):
        validate_upload(b"hello", "a.txt", tiny)


def test_file_names_cannot_escape_the_upload_folder():
    assert safe_name("../../etc/passwd") == "passwd"
    assert safe_name("..\\..\\boot.ini") == "boot.ini"


def element(text, kind=ElementType.TEXT, section=("S1",), page=1):
    return Element(kind, text, "doc", "note.pdf", "pdf", page=page, section_path=list(section))


def test_chunking_respects_limits_overlap_and_atomic_tables(offline_settings):
    long_a = " ".join(f"Sentence number {i} describes the heart failure plan in detail." for i in range(80))
    long_b = " ".join(f"Item {i} covers the diabetes follow up and the insulin dose." for i in range(80))
    table = "| a | b |\n|---|---|\n| 1 | 2 |"
    chunks = chunk_elements(
        [element(long_a), element(table, ElementType.TABLE), element(long_b, section=("S2",))],
        fake_sentence_embedder,
        offline_settings,
    )
    first = [c for c in chunks if c.section_path == ["S1"] and c.modality == "text"]
    second = [c for c in chunks if c.section_path == ["S2"]]
    assert len(first) > 1 and len(second) > 1
    assert all(c.token_count <= offline_settings.chunk_max_tokens for c in chunks)
    assert all(c.token_count >= offline_settings.chunk_min_tokens for c in first)
    # overlap: a chunk repeats the tail of its predecessor in the same section, never across sections
    assert first[1].display_text.split(".")[0] in first[0].display_text
    assert "heart failure" not in second[0].display_text
    assert [c.display_text for c in chunks if c.modality == "table"] == [table]
    assert chunks[0].embed_text.startswith("[note.pdf | S1 | p. 1]\n") and "[note.pdf" not in chunks[0].display_text


def test_oversized_table_is_split_with_header():
    table = "| code | text |\n|---|---|\n" + "\n".join(f"| A{i} | description of code {i} |" for i in range(60))
    parts = split_table(table, 100)
    assert len(parts) > 1
    assert all(p.startswith("| code | text |") and count_tokens(p) <= 100 for p in parts)


def test_pipeline_is_idempotent_and_delete_removes_everything(empty_services, vision):
    path = next(SAMPLES.glob("04_*"))
    record = empty_services.pipeline.ingest_path(path)
    points, calls = empty_services.store.count(), len(vision.calls)
    assert record.status == JobStatus.READY and record.counts["images"] == 2 and points > 0
    assert empty_services.pipeline.register(path.read_bytes(), path.name)[1] is False
    empty_services.pipeline.process(record.doc_id)  # reprocessing replaces points and uses the caption cache
    assert empty_services.store.count() == points and len(vision.calls) == calls
    assert empty_services.pipeline.delete(record.doc_id)
    assert empty_services.store.count() == 0 and not (empty_services.settings.media_path / record.doc_id).exists()


def test_vision_failure_marks_warnings_or_failure(empty_services, vision):
    vision.fail = True
    mixed = empty_services.pipeline.ingest_path(next(SAMPLES.glob("01_*")))
    assert mixed.status == JobStatus.READY_WITH_WARNINGS
    assert any("ocr_failed" in w for w in mixed.warnings)
    scanned = empty_services.pipeline.ingest_path(next(SAMPLES.glob("02_*")))
    assert scanned.status == JobStatus.FAILED and "ocr_failed" in scanned.error


def test_corrupt_file_fails_cleanly(empty_services):
    record, _ = empty_services.pipeline.register(b"%PDF-1.7 not really", "broken.pdf")
    assert empty_services.pipeline.process(record.doc_id).status == JobStatus.FAILED
