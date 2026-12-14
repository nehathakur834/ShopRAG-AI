"""Paragraph-aware chunking with configurable word overlap."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.rag.extract import ExtractedPage

_QA_START = re.compile(r"^\s*(?:Q|Question)\s*[:.)]", re.IGNORECASE)
_SECTION_START = re.compile(r"^\s*\d{1,2}[.)]\s+[^\n]{2,120}(?=\n|$)")


@dataclass
class Chunk:
    index: int
    page_number: int | None
    text: str
    word_count: int


def _words(text: str) -> list[str]:
    return re.findall(r"\S+", text)


def chunk_pages(
    pages: list[ExtractedPage], *, chunk_words: int = 350, overlap: int = 50
) -> list[Chunk]:
    if chunk_words < 50:
        chunk_words = 50
    if overlap < 0:
        overlap = 0
    if overlap >= chunk_words:
        overlap = max(0, chunk_words // 4)

    chunks: list[Chunk] = []
    counter = 0
    for page in pages:
        text = (page.text or "").replace("\x00", " ").strip()
        if not text:
            continue
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
        if not paragraphs:
            paragraphs = [text]

        # Policy files commonly put a numbered heading and its body in the same
        # paragraph. Keep each numbered section as its own retrieval unit so a
        # focused passage (for example, exchanges or duplicate payments) gets a
        # useful embedding instead of being diluted by the entire policy.
        blocks: list[tuple[bool, list[str]]] = []
        block: list[str] = []
        in_section = False
        for paragraph in paragraphs:
            if _SECTION_START.match(paragraph):
                if block:
                    blocks.append((in_section, block))
                block = [paragraph]
                in_section = True
            else:
                block.append(paragraph)
        if block:
            blocks.append((in_section, block))

        current: list[str] = []
        for is_section, block_paragraphs in blocks:
            if is_section:
                if current:
                    chunks.append(
                        Chunk(counter, page.page_number, " ".join(current), len(current))
                    )
                    counter += 1
                    current = []
                section_words = _words(" ".join(block_paragraphs))
                for start in range(0, len(section_words), chunk_words):
                    piece = section_words[start : start + chunk_words]
                    chunks.append(
                        Chunk(counter, page.page_number, " ".join(piece), len(piece))
                    )
                    counter += 1
                continue

            for paragraph in block_paragraphs:
                para_words = _words(paragraph)
                if not para_words:
                    continue

                # Keep FAQ question/answer pairs together instead of combining
                # unrelated answers into one broad embedding chunk.
                if _QA_START.match(paragraph) and len(para_words) <= chunk_words:
                    if current:
                        chunks.append(
                            Chunk(counter, page.page_number, " ".join(current), len(current))
                        )
                        counter += 1
                        current = current[-overlap:] if overlap else []
                    chunks.append(
                        Chunk(counter, page.page_number, " ".join(para_words), len(para_words))
                    )
                    counter += 1
                    continue

                if len(para_words) > chunk_words:
                    # Hard-split pathological paragraphs.
                    for i in range(0, len(para_words), chunk_words):
                        piece = para_words[i : i + chunk_words]
                        if current:
                            chunks.append(
                                Chunk(counter, page.page_number, " ".join(current), len(current))
                            )
                            counter += 1
                            current = current[-overlap:] if overlap else []
                        chunks.append(
                            Chunk(counter, page.page_number, " ".join(piece), len(piece))
                        )
                        counter += 1
                        current = []
                    continue

                if len(current) + len(para_words) > chunk_words and current:
                    chunks.append(Chunk(counter, page.page_number, " ".join(current), len(current)))
                    counter += 1
                    current = current[-overlap:] if overlap else []
                current.extend(para_words)

        if current:
            chunks.append(Chunk(counter, page.page_number, " ".join(current), len(current)))
            counter += 1
    return chunks
