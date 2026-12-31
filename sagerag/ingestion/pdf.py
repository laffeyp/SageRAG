"""What a PDF says of itself: its bookmarks, and whether it has text of its own."""

from __future__ import annotations

from pathlib import Path

from sagerag.document import PDF_SUFFIX


def pdf_outline(path: Path) -> list[tuple[int, str, int]]:
    """The PDF's own outline as (level, title, page_no from 1). [] for a file that
    is not a PDF, has no outline, or cannot be read."""
    if not str(path).lower().endswith(PDF_SUFFIX):
        return []
    try:
        import pypdfium2 as pdfium

        out = []
        for mark in pdfium.PdfDocument(str(path)).get_toc():
            dest = mark.get_dest()
            index = dest.get_index() if dest else None
            title = " ".join((mark.get_title() or "").split())
            if title and index is not None:
                out.append((mark.level, title, index + 1))
        return out
    except Exception:  # noqa: BLE001 -- pdfium on a damaged file can raise any; an outline only helps
        return []


def _pdf_needs_ocr(path: Path) -> bool:
    """True only for a scanned PDF (near-zero text layer).

    OCR is a fallback for pages with no text, not the default path (round-2
    spec 1.4). A born-digital PDF already carries its text; OCRing it re-reads
    text that is already there and costs ~20s/page for nothing. Probe the text
    layer with pypdfium2; non-PDF inputs never need it.
    """
    p = str(path)
    if not p.lower().endswith(PDF_SUFFIX):
        return False
    try:
        import pypdfium2 as pdfium
    except ImportError:
        return False  # cannot probe; take the no-OCR path
    try:
        doc = pdfium.PdfDocument(p)
        n = len(doc)
        if n == 0:
            return False
        step = max(1, n // 12)
        pages = chars = 0
        for i in range(0, n, step):
            chars += len(doc[i].get_textpage().get_text_range().strip())
            pages += 1
        return (chars / pages) < 50  # avg chars/page below 50 => scanned
    except Exception:  # noqa: BLE001 -- pdfium on a damaged file can raise any; reading it reports the damage
        return False
