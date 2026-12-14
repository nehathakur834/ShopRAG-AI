"""Validate and extract text from PDF, DOCX, TXT and CSV policy documents."""

from __future__ import annotations

import csv
import io
import zipfile
from dataclasses import dataclass
from pathlib import Path

import fitz  # PyMuPDF
from docx import Document as DocxDocument

from app.core.errors import ValidationError

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt", ".csv"}

ALLOWED_CONTENT_TYPES = {
    ".pdf": {"application/pdf", "application/x-pdf", "application/octet-stream"},
    ".docx": {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/zip",
        "application/octet-stream",
    },
    ".txt": {"text/plain", "text/markdown", "application/octet-stream"},
    ".csv": {"text/csv", "application/csv", "text/plain", "application/vnd.ms-excel"},
}


class ExtractionError(ValidationError):
    code = "document_extraction_failed"


class ScannedDocumentError(ExtractionError):
    code = "scanned_pdf_unsupported"


@dataclass
class ExtractedPage:
    page_number: int | None
    text: str


def validate_upload(filename: str, content_type: str | None, data: bytes) -> str:
    """Return the validated extension or raise ValidationError."""
    ext = Path(filename or "").suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValidationError(
            "Unsupported file type. Upload PDF, DOCX, TXT or CSV.",
            code="unsupported_document_type",
            details={"allowed": sorted(ALLOWED_EXTENSIONS)},
        )
    if not data:
        raise ValidationError("The uploaded file is empty", code="empty_document")

    declared = (content_type or "").split(";")[0].strip().lower()
    if declared and declared not in ALLOWED_CONTENT_TYPES[ext]:
        raise ValidationError(
            "The declared content type does not match the file type.",
            code="content_type_mismatch",
            details={"declared": declared, "expected": sorted(ALLOWED_CONTENT_TYPES[ext])},
        )

    if ext == ".pdf" and not data.startswith(b"%PDF-"):
        raise ValidationError("File is not a valid PDF", code="invalid_document_content")
    if ext == ".docx":
        if not data.startswith(b"PK"):
            raise ValidationError("File is not a valid DOCX archive", code="invalid_document_content")
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                names = set(archive.namelist())
                if "word/document.xml" not in names:
                    raise ValidationError(
                        "DOCX archive is missing word/document.xml",
                        code="invalid_document_content",
                    )
                # Reject zip bombs / absurd expansion.
                total = sum(info.file_size for info in archive.infolist())
                if total > 80 * 1024 * 1024:
                    raise ValidationError("DOCX expands beyond the safe limit", code="document_too_large")
        except zipfile.BadZipFile as exc:
            raise ValidationError("File is not a valid DOCX archive", code="invalid_document_content") from exc
    if ext in {".txt", ".csv"}:
        if b"\x00" in data[:4096]:
            raise ValidationError("Text document contains binary data", code="invalid_document_content")
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            try:
                data.decode("cp1252")
            except UnicodeDecodeError as exc:
                raise ValidationError(
                    "Text document is not valid UTF-8 or Windows-1252",
                    code="invalid_document_content",
                ) from exc
    return ext


def _decode_text(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def extract_pages(path: Path, ext: str) -> list[ExtractedPage]:
    if not path.exists():
        raise ExtractionError("Uploaded file is missing on disk", code="document_missing")
    if ext == ".pdf":
        return _extract_pdf(path)
    if ext == ".docx":
        return _extract_docx(path)
    if ext == ".csv":
        return _extract_csv(path)
    text = _decode_text(path.read_bytes())
    return [ExtractedPage(page_number=None, text=text)]


def _extract_pdf(path: Path) -> list[ExtractedPage]:
    pages: list[ExtractedPage] = []
    try:
        with fitz.open(path) as doc:
            for number, page in enumerate(doc, start=1):
                pages.append(ExtractedPage(page_number=number, text=page.get_text("text")))
    except Exception as exc:  # noqa: BLE001
        raise ExtractionError(f"Could not read PDF: {exc}", code="invalid_pdf") from exc
    total_chars = sum(len(p.text.strip()) for p in pages)
    if total_chars < 20:
        raise ScannedDocumentError(
            "This PDF has no extractable text (it may be scanned). OCR is not enabled.",
            code="scanned_pdf_unsupported",
        )
    return pages


def _extract_docx(path: Path) -> list[ExtractedPage]:
    try:
        document = DocxDocument(str(path))
    except Exception as exc:  # noqa: BLE001
        raise ExtractionError(f"Could not read DOCX: {exc}", code="invalid_docx") from exc
    parts: list[str] = []
    for paragraph in document.paragraphs:
        if paragraph.text.strip():
            parts.append(paragraph.text.strip())
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            if any(cells):
                parts.append(" | ".join(cells))
    text = "\n\n".join(parts)
    if not text.strip():
        raise ExtractionError("DOCX contains no extractable text", code="empty_document")
    return [ExtractedPage(page_number=None, text=text)]


def _extract_csv(path: Path) -> list[ExtractedPage]:
    text = _decode_text(path.read_bytes())
    try:
        rows = list(csv.reader(io.StringIO(text)))
    except csv.Error as exc:
        raise ExtractionError(f"Could not parse CSV: {exc}", code="invalid_csv") from exc
    lines = [" | ".join(cell.strip() for cell in row if cell is not None) for row in rows]
    cleaned = "\n".join(line for line in lines if line.strip())
    if not cleaned.strip():
        raise ExtractionError("CSV contains no readable rows", code="empty_document")
    return [ExtractedPage(page_number=None, text=cleaned)]
