"""What is read from a file: its passages, tables, figures and pages."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

TEXT_SUFFIXES = frozenset(
    {".md", ".txt", ".py", ".js", ".ts", ".go", ".rs", ".java", ".c", ".h", ".cpp", ".rb", ".sh", ".sql"}
)
DOCLING_SUFFIXES = frozenset({".pdf", ".epub", ".docx", ".html", ".htm"})
STRUCTURES = ("docling", "own")


@dataclass
class FigureData:
    image_png: bytes
    page: int
    bbox: str  # JSON {"l","t","r","b","origin"} in PDF points
    caption: str  # nearby caption text from the document, "" when none


@dataclass
class TableData:
    markdown: str  # the table serialized as a Markdown table
    page: int
    caption: str  # nearby caption text, "" when none


@dataclass
class Passage:
    """One passage as Docling's chunker cut it."""

    text: str
    headings: tuple[str, ...]  # the headings it falls under, outermost first
    page: int | None
    kind: str  # paragraph | table | code


@dataclass
class DecorativeFigure:
    page: int
    reason: str  # the classifier class


@dataclass
class ExtractResult:
    markdown: str
    element_count: int
    table_count: int
    figure_count: int  # content figures (decoratives excluded)
    engine: str
    figures: list[FigureData] = field(default_factory=list)  # content figures only
    decoratives: list[DecorativeFigure] = field(default_factory=list)
    # Page provenance: (char_offset, page_no) breakpoints into `markdown`, ascending by
    # offset. The page of char c is the page of the last breakpoint with offset <= c; a
    # char before the first breakpoint has no page. None when the source has no pages
    # (TextExtractor).
    page_map: list[tuple[int, int]] | None = None
    # Tables lifted out of `markdown` and emitted as their own kind="table" chunks
    # so a table stays one unit instead of being split by the chunker.
    tables: list[TableData] = field(default_factory=list)
    # The document page by page, tables included: (page_no, markdown), ascending.
    # Empty when the source has no pages.
    pages: list[tuple[int, str]] = field(default_factory=list)
    # The PDF's own outline (its bookmarks): (level from 0, title, page_no), in order.
    # Empty when the file has none.
    outline: list[tuple[int, str, int]] = field(default_factory=list)
    # The passages, when Docling cut them (structure "docling"); None when the build is to
    # chunk `markdown` itself. Contents pages and back indexes are already left out, and
    # `left_out` counts them.
    passages: list[Passage] | None = None
    left_out: int = 0


def page_at(page_map: list[tuple[int, int]] | None, offset: int) -> int | None:
    """Page of the char at `offset` under `page_map` (None if no map or before its first breakpoint)."""
    if not page_map:
        return None
    lo, hi, hit = 0, len(page_map) - 1, None
    while lo <= hi:
        mid = (lo + hi) // 2
        if page_map[mid][0] <= offset:
            hit = page_map[mid][1]
            lo = mid + 1
        else:
            hi = mid - 1
    return hit


class Extractor(Protocol):
    engine: str

    def extract(self, path) -> ExtractResult: ...
