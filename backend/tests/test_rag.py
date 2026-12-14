"""Document validation, chunking, ingestion and PostgreSQL vector retrieval tests."""

from __future__ import annotations

import asyncio
import threading
from pathlib import Path

import fitz
import pytest

from app.core.errors import ValidationError
from app.rag.chunk import chunk_pages
from app.rag.extract import ScannedDocumentError, extract_pages, validate_upload
from app.rag.service import RagService, rag_service
from conftest import login


async def test_embedder_is_initialized_off_event_loop(monkeypatch) -> None:
    import app.rag.service as rag_service_module

    loop_thread = threading.get_ident()
    initialization_threads = []

    class StubEmbedder:
        kind = "test"

    def create_embedder():
        initialization_threads.append(threading.get_ident())
        return StubEmbedder()

    monkeypatch.setattr(rag_service_module, "get_embedder", create_embedder)
    service = RagService()
    embedder = await service._get_embedder()

    assert embedder.kind == "test"
    assert initialization_threads[0] != loop_thread


def test_chunking_overlap_and_pages() -> None:
    words = " ".join(f"word{i}" for i in range(30))
    from app.rag.extract import ExtractedPage

    pages = [
        ExtractedPage(page_number=1, text=f"{words}\n\n{words}"),
        ExtractedPage(page_number=2, text=words),
    ]
    chunks = chunk_pages(pages, chunk_words=50, overlap=10)
    assert len(chunks) >= 3
    assert all(chunk.word_count <= 50 for chunk in chunks)
    assert {chunk.page_number for chunk in chunks} == {1, 2}
    first_words = chunks[0].text.split()
    second_words = chunks[1].text.split()
    assert first_words[-10:] == second_words[:10]


def test_validate_rejects_unsupported_extension() -> None:
    with pytest.raises(ValidationError) as exc:
        validate_upload("payload.exe", "application/octet-stream", b"MZ....")
    assert exc.value.code == "unsupported_document_type"


def test_validate_rejects_fake_pdf_and_mime_mismatch() -> None:
    with pytest.raises(ValidationError):
        validate_upload("policy.pdf", "application/pdf", b"not a real pdf")
    with pytest.raises(ValidationError) as exc:
        validate_upload("policy.txt", "application/pdf", b"hello world")
    assert exc.value.code == "content_type_mismatch"


def test_validate_rejects_binary_text() -> None:
    with pytest.raises(ValidationError):
        validate_upload("policy.txt", "text/plain", b"hello\x00world")


def test_scanned_pdf_is_reported(tmp_path: Path) -> None:
    pdf_path = tmp_path / "scanned.pdf"
    document = fitz.open()
    document.new_page()
    document.save(pdf_path)
    document.close()
    with pytest.raises(ScannedDocumentError):
        extract_pages(pdf_path, ".pdf")


def test_extract_txt_and_docx(tmp_path: Path) -> None:
    txt = tmp_path / "policy.txt"
    txt.write_text("Hello policy text with enough characters to be valid.")
    pages = extract_pages(txt, ".txt")
    assert pages[0].text.startswith("Hello policy")

    from docx import Document as DocxDocument

    docx_path = tmp_path / "policy.docx"
    document = DocxDocument()
    document.add_paragraph("DOCX paragraph policy text.")
    document.save(docx_path)
    docx_pages = extract_pages(docx_path, ".docx")
    assert "DOCX paragraph policy text." in docx_pages[0].text


def test_extract_csv_rows(tmp_path: Path) -> None:
    csv_path = tmp_path / "faq.csv"
    csv_path.write_text(
        "question,answer\nReturn window,7 calendar days\nWarranty,12 months\n"
    )
    pages = extract_pages(csv_path, ".csv")
    assert pages[0].text.startswith("question | answer")
    assert "Return window | 7 calendar days" in pages[0].text


async def test_admin_upload_indexes_and_deduplicates(admin_client, world) -> None:
    content = (
        b"Warranty policy. Electronics carry a 12 month manufacturer warranty. "
        b"Accidental damage is not covered. Claims require the order number and photos."
    )
    files = {"file": ("warranty_policy.txt", content, "text/plain")}
    upload = await admin_client.post("/api/admin/documents/upload", files=files)
    assert upload.status_code == 202, upload.text
    document = upload.json()
    assert document["deduplicated"] is False

    status = document["status"]
    for _ in range(40):
        listing = await admin_client.get("/api/admin/documents")
        row = next(item for item in listing.json()["items"] if item["id"] == document["id"])
        status = row["status"]
        if status in {"INDEXED", "FAILED"}:
            break
        await asyncio.sleep(0.15)
    assert status == "INDEXED", row
    assert row["chunk_count"] >= 1

    passages, meta = await rag_service.search("What does the warranty cover?")
    assert passages, meta
    assert passages[0].document_name == "warranty_policy.txt"

    duplicate = await admin_client.post("/api/admin/documents/upload", files=files)
    assert duplicate.status_code == 202
    assert duplicate.json()["deduplicated"] is True
    assert duplicate.json()["id"] == document["id"]


async def test_scanned_upload_becomes_failed(admin_client, world) -> None:
    document = fitz.open()
    document.new_page()
    pdf_bytes = document.tobytes()
    document.close()

    upload = await admin_client.post(
        "/api/admin/documents/upload",
        files={"file": ("scan.pdf", pdf_bytes, "application/pdf")},
    )
    assert upload.status_code == 202
    document_id = upload.json()["id"]

    row = None
    for _ in range(40):
        listing = await admin_client.get("/api/admin/documents")
        row = next(item for item in listing.json()["items"] if item["id"] == document_id)
        if row["status"] in {"INDEXED", "FAILED"}:
            break
        await asyncio.sleep(0.15)
    assert row["status"] == "FAILED"
    assert "scanned" in (row["error"] or "").lower()


async def test_reindex_all_rebuilds(admin_client, world) -> None:
    response = await admin_client.post("/api/admin/documents/reindex", json={})
    assert response.status_code == 200
    assert "chunks" in response.json()
