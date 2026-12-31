"""What a person should look at in a PDF before building a pack from it.

It reads each PDF's text and bookmarks, which takes seconds, and writes nothing.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from sagerag.document import DOCLING_SUFFIXES, PDF_SUFFIX, TEXT_SUFFIXES
from sagerag.ingestion.pdf import _pdf_needs_ocr, pdf_outline
from sagerag.ingestion.titles import index_pages

NOT_LETTERS = "[\\W_]+"
# "Chapter 4: Comments" in the bookmarks is often "Comments" on the page.
_NUMBER = re.compile(r"^(?:(?:chapter|part|appendix)\s+\w+|\d+(?:\.\d+)*)[\s.:—–-]+", re.IGNORECASE)


@dataclass
class Report:
    name: str
    pages: int = 0
    bookmarks: int = 0
    depth: int = 0  # levels of bookmarks; 0 when there are none
    left_out: tuple[int, ...] = ()  # pages the bookmarks call the index
    notes: list[str] = field(default_factory=list)  # what a person should look at


def _key(text: str) -> str:
    return re.sub(NOT_LETTERS, "", text.casefold())


def _on(title: str, page_text: str) -> bool:
    return any(k in page_text for k in {_key(title), _key(_NUMBER.sub("", title))} if k) or not _key(title)


def ranges(pages: Iterable[int]) -> str:
    """'5-8, 95-100' for a set of page numbers."""
    out: list[list[int]] = []
    for n in sorted(pages):
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in out)


def check_file(path: Path) -> Report:
    report = Report(path.name)
    suffix = path.suffix.lower()
    if suffix != PDF_SUFFIX:
        if suffix not in DOCLING_SUFFIXES | TEXT_SUFFIXES:
            report.notes.append("not a kind of file SageRAG reads; it will be skipped")
        return report
    import pypdfium2 as pdfium

    try:
        doc = pdfium.PdfDocument(str(path))
        report.pages = len(doc)
    except (OSError, pdfium.PdfiumError) as exc:  # not there, not allowed, or not a PDF pdfium can open
        report.notes.append(f"cannot be opened ({type(exc).__name__}); it will be skipped")
        return report
    if _pdf_needs_ocr(path):
        report.notes.append("scanned: it has no text of its own, so it will be read by OCR")
    outline = pdf_outline(path)
    report.bookmarks = len(outline)
    report.depth = len({level for level, _, _ in outline})
    report.left_out = tuple(sorted(index_pages(outline, report.pages)))
    if not outline:
        report.notes.append("no bookmarks: section titles will come from numbering and font size")
    elif report.pages / report.bookmarks > 25:
        report.notes.append(
            f"few bookmarks for its length ({report.bookmarks} for {report.pages} pages): "
            "titles below them will come from numbering and font size"
        )
    texts: dict[int, str] = {}
    lost = []
    for _, title, page in outline:
        if page not in texts:
            texts[page] = _key(doc[page - 1].get_textpage().get_text_range())
        if not _on(title, texts[page]):
            lost.append(f"{title} (p.{page})")
    if lost:
        shown = "; ".join(lost[:5]) + (f"; and {len(lost) - 5} more" if len(lost) > 5 else "")
        report.notes.append(f"bookmarks whose words are not on their page: {shown}")
    return report


def check(path: str | Path) -> list[Report]:
    path = Path(path)
    files = (
        [path] if path.is_file() else sorted(p for p in path.rglob("*") if p.is_file() and not p.name.startswith("."))
    )
    return [check_file(p) for p in files]
