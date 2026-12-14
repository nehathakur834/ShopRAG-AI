"""Generate sample PDF/DOCX policy documents for the admin upload demo.

Usage (from the repository root):
    .venv/bin/python scripts/generate_sample_policies.py

The generated files are written to ``policies/samples/`` and can be uploaded
through the admin dashboard or ``POST /api/admin/documents/upload``.
"""

from __future__ import annotations

from pathlib import Path

import fitz
from docx import Document

ROOT = Path(__file__).resolve().parents[1]
POLICIES = ROOT / "policies"
OUTPUT = POLICIES / "samples"


def _text(name: str) -> str:
    return (POLICIES / name).read_text(encoding="utf-8")


def _pdf(source: str, destination: Path) -> None:
    body = _text(source)
    document = fitz.open()
    page = document.new_page()
    margin = 54
    rect = fitz.Rect(margin, margin, page.rect.width - margin, page.rect.height - margin)
    remaining = body
    while remaining:
        result = page.insert_textbox(rect, remaining, fontsize=10.5, fontname="helv")
        if result >= 0:
            break
        # Text did not fit: keep the part that did and continue on a new page.
        cutoff = max(200, int(len(remaining) * 0.8))
        page.insert_textbox(rect, remaining[:cutoff], fontsize=10.5, fontname="helv")
        remaining = remaining[cutoff:]
        page = document.new_page()
        rect = fitz.Rect(margin, margin, page.rect.width - margin, page.rect.height - margin)
    document.set_metadata({"title": source, "author": "ShopAssist Live demo"})
    document.save(destination)
    document.close()


def _docx(source: str, destination: Path) -> None:
    document = Document()
    document.add_heading("ShopAssist Live — Warranty Policy", level=1)
    for block in _text(source).split("\n\n"):
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if not lines:
            continue
        if len(lines) == 1 and len(lines[0]) < 90:
            document.add_heading(lines[0], level=2)
        else:
            document.add_paragraph(" ".join(lines))
    table = document.add_table(rows=1, cols=2)
    table.style = "Light Grid Accent 1"
    table.rows[0].cells[0].text = "Covered"
    table.rows[0].cells[1].text = "Not covered"
    row = table.add_row().cells
    row[0].text = "Manufacturing defects for 12 months"
    row[1].text = "Accidental or liquid damage"
    document.save(destination)


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    _pdf("returns_policy.txt", OUTPUT / "returns_policy.pdf")
    _docx("warranty_policy.txt", OUTPUT / "warranty_policy.docx")
    print(f"wrote {OUTPUT / 'returns_policy.pdf'}")
    print(f"wrote {OUTPUT / 'warranty_policy.docx'}")


if __name__ == "__main__":
    main()
