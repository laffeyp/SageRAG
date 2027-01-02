"""What is read from a file: its passages, tables, figures and pages."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Protocol

MARKDOWN_SUFFIX = ".md"
TEXT_SUFFIXES = frozenset(
    {MARKDOWN_SUFFIX, ".txt", ".py", ".js", ".ts", ".go", ".rs", ".java", ".c", ".h", ".cpp", ".rb", ".sh", ".sql"}
)
DOCLING_SUFFIXES = frozenset({".pdf", ".epub", ".docx", ".html", ".htm"})
SECTION_SEP = " > "
ENCODING = "utf-8"  # of every text file read or written
PDF_SUFFIX = ".pdf"


class Structure(StrEnum):
    """What divides and titles a PDF."""

    DOCLING = "docling"  # Docling's own headings and chunker
    OWN = "own"  # `titles` and `chunking`


class Engine(StrEnum):
    """What read a file."""

    DOCLING = "docling"
    TEXT = "text"


class PassageKind(StrEnum):
    PARAGRAPH = "paragraph"
    TABLE = "table"
    CODE = "code"
    FIGURE_CAPTION = "figure_caption"


@dataclass
class Figure:
    """A picture in a document, and its caption: the document's own, or a vision model's."""

    image_png: bytes
    page: int
    bbox: str  # JSON {"l","t","r","b","origin"} in PDF points
    caption: str  # "" when there is none
    image_path: str = ""  # where the pack keeps it, relative to the pack's folder


@dataclass
class Passage:
    """A piece of a document that is found and shown as one."""

    text: str
    headings: tuple[str, ...] = ()  # the headings it falls under, outermost first
    page: int | None = None  # the page it starts on, for a source with pages
    kind: PassageKind = PassageKind.PARAGRAPH
    part: int | None = None  # the numbered part it is in, for a source without pages
    char_start: int = 0  # where it stood in the text it was cut from, if it was
    char_end: int | None = None
    figure: Figure | None = None  # for a caption, the figure it describes

    @property
    def section(self) -> str | None:
        return SECTION_SEP.join(self.headings) or None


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
    engine: Engine
    figures: list[Figure] = field(default_factory=list)  # content figures only
    decoratives: list[DecorativeFigure] = field(default_factory=list)
    # Page provenance: (char_offset, page_no) breakpoints into `markdown`, ascending by
    # offset. The page of char c is the page of the last breakpoint with offset <= c; a
    # char before the first breakpoint has no page. None when the source has no pages
    # (TextExtractor).
    page_map: list[tuple[int, int]] | None = None
    # Tables lifted out of `markdown` and emitted as their own kind="table" chunks
    # so a table stays one unit instead of being split by the chunker.
    tables: list[Passage] = field(default_factory=list)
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
    # Whether a `#` line of `markdown` is a heading. False for a text file that is not
    # Markdown, where such a line is a comment or plain text.
    markdown_headings: bool = True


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


class ChunkTokenizer(Protocol):
    """Counts text in the tokens of one model, and says where each token starts."""

    name: str

    def count(self, text: str) -> int: ...

    def char_starts(self, text: str) -> list[int]: ...


class Extractor(Protocol):
    engine: Engine

    def extract(self, path: Path) -> ExtractResult: ...
