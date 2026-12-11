"""extraction.py -- the Extractor interface and its adapters (round-2 spec section 1).

An `Extractor` turns one source file into Markdown plus element/table/figure
counts. `build_pack` depends only on this protocol.

- `TextExtractor` (engine "text"): .md/.txt/code, read as UTF-8 and returned
  verbatim. A non-UTF-8 file raises UnicodeDecodeError.
- `DoclingExtractor` (engine "docling"): PDF/EPUB/DOCX/HTML via Docling.
  `docling` is imported lazily inside `extract`, so this module imports
  without it installed.
- `default_extractor()` dispatches by file suffix and raises `NoExtractor`
  for a suffix no adapter handles.

`ExtractResult.page_map` carries page provenance (round-2 spec 1.5): breakpoints
`(char_offset, page_no)` into `markdown`. See `_markdown_with_pages` and `page_at`.

Docling bridge mapping (verified against docling 2.156.0): see
WORKING_AGREEMENT.md, "External SDK bridge mappings".
"""
from __future__ import annotations

import io
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

TEXT_SUFFIXES = frozenset(
    {".md", ".txt", ".py", ".js", ".ts", ".go", ".rs", ".java", ".c", ".h", ".cpp", ".rb", ".sh", ".sql"}
)
DOCLING_SUFFIXES = frozenset({".pdf", ".epub", ".docx", ".html", ".htm"})


class NoExtractor(Exception):
    """No registered adapter handles this file's suffix."""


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


# Picture classes dropped as non-content (Docling DocumentFigureClassifier labels).
# Everything else, including "other", unknown, or an unclassified picture, is kept.
DECORATIVE_CLASSES = frozenset(
    {"logo", "icon", "bar_code", "qr_code", "signature", "stamp", "page_thumbnail"}
)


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
    # (spec 1.2), so a table stays one unit instead of being split by the chunker.
    tables: list[TableData] = field(default_factory=list)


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


def _markdown_with_pages(doc) -> tuple[str, list[tuple[int, int]], list["TableData"]]:
    """Serialize `doc`, splitting tables out and recording each part's start page.

    Subclasses docling-core's MarkdownDocSerializer (the class `export_to_markdown`
    uses) to capture the per-part SerializationResults, whose `spans` name the
    DocItems each part came from. The chunkable markdown is the "\\n\\n".join of the
    non-table parts, so a part's start offset is the running sum of len(text) + 2
    and the page map stays exact over the text the chunker sees. Table parts are
    pulled out into TableData (emitted later as kind="table" chunks, spec 1.2) so a
    table stays one unit rather than split by the chunker or mangled into prose —
    the `MarkdownParams(labels=...)` include-filter does NOT drop tables from the
    serialized text (verified: lifted tables remained inline), so the split is done
    here by skipping table parts in the walk. A part's page is the first provenance
    page of its items; a paragraph Docling merged across a page break takes the
    page it starts on.
    """
    from docling_core.transforms.serializer.markdown import MarkdownDocSerializer, MarkdownParams
    from docling_core.types.doc import TableItem

    captured: list = []

    class _Capture(MarkdownDocSerializer):
        def serialize_doc(self, *, parts, **kwargs):
            captured.extend(parts)
            return super().serialize_doc(parts=parts, **kwargs)

    _Capture(doc=doc, params=MarkdownParams()).serialize()

    texts: list[str] = []
    page_map: list[tuple[int, int]] = []
    tables: list[TableData] = []
    offset = 0
    last_page = None
    for part in (p for p in captured if p.text):
        page = next((pr.page_no for sp in part.spans for pr in sp.item.prov), None)
        if any(isinstance(getattr(sp, "item", None), TableItem) for sp in part.spans):
            tables.append(TableData(part.text, page if page is not None else 0, ""))
            continue
        if page is not None and page != last_page:
            page_map.append((offset, page))
            last_page = page
        texts.append(part.text)
        offset += len(part.text) + 2
    return "\n\n".join(texts), page_map, tables


class Extractor(Protocol):
    engine: str

    def extract(self, path) -> ExtractResult: ...


class TextExtractor:
    engine = "text"

    def extract(self, path) -> ExtractResult:
        text = Path(path).read_bytes().decode("utf-8")  # raises UnicodeDecodeError
        elements = sum(1 for line in text.splitlines() if line.strip()) or 1
        return ExtractResult(text, elements, 0, 0, self.engine)


def _picture_class(pic) -> str | None:
    """Top predicted class of a classified PictureItem (pic.meta.classification), else None."""
    meta = getattr(pic, "meta", None)
    cls = getattr(meta, "classification", None)
    if cls is None or not cls.predictions:
        return None
    return cls.get_main_prediction().class_name


def _pdf_needs_ocr(path) -> bool:
    """True only for a scanned PDF (near-zero text layer).

    OCR is a fallback for pages with no text, not the default path (round-2
    spec 1.4). A born-digital PDF already carries its text; OCRing it re-reads
    text that is already there and costs ~20s/page for nothing. Probe the text
    layer with pypdfium2; non-PDF inputs never need it.
    """
    p = str(path)
    if not p.lower().endswith(".pdf"):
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
    except Exception:
        return False


class DoclingExtractor:
    engine = "docling"

    def __init__(self) -> None:
        self._converters: dict[bool, object] = {}  # keyed by do_ocr

    def _converter_for(self, do_ocr: bool):
        if do_ocr in self._converters:
            return self._converters[do_ocr]
        try:
            from docling.document_converter import DocumentConverter
        except ImportError as exc:
            raise ImportError(
                "DoclingExtractor needs the 'docling' package. Install it with: pip install docling"
            ) from exc
        from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions, TableFormerMode
        from docling.document_converter import PdfFormatOption

        # generate_picture_images is off by default; without it get_image() is None.
        # do_picture_classification labels each picture (logo, icon, chart, ...) so
        # decoratives can be dropped before captioning.
        opts = PdfPipelineOptions(
            generate_picture_images=True, images_scale=2.0, do_picture_classification=True
        )
        # Parameters inspected from installed docling source (WORKING_AGREEMENT bridge
        # note): threads sized to the host, device auto, table mode ACCURATE always —
        # a correctness tool, not a speed one (user, 2026-12-08); never the fast button.
        opts.accelerator_options = AcceleratorOptions(
            num_threads=os.cpu_count() or 4, device=AcceleratorDevice.AUTO
        )
        opts.table_structure_options.mode = TableFormerMode.ACCURATE
        # OCR runs only for scanned PDFs, decided per document by _pdf_needs_ocr.
        opts.do_ocr = do_ocr
        conv = DocumentConverter(
            format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)}
        )
        self._converters[do_ocr] = conv
        return conv

    def extract(self, path) -> ExtractResult:
        doc = self._converter_for(_pdf_needs_ocr(path)).convert(str(path)).document
        markdown, page_map, tables = _markdown_with_pages(doc)
        # element_count: every item yielded by the document tree walk
        # (text, section headers, list items, tables, pictures, code, formulas).
        element_count = sum(1 for _ in doc.iterate_items())
        figures = []
        decoratives = []
        content_count = 0
        for pic in doc.pictures:
            cls = _picture_class(pic)
            if cls in DECORATIVE_CLASSES:
                decoratives.append(DecorativeFigure(pic.prov[0].page_no if pic.prov else 0, cls))
                continue
            content_count += 1
            img = pic.get_image(doc)
            if img is None or not pic.prov:
                continue  # figure_count still counts it; build reports the gap via figure_count
            buf = io.BytesIO()
            img.convert("RGB").save(buf, format="PNG")
            prov = pic.prov[0]
            bb = prov.bbox
            bbox = json.dumps(
                {"l": bb.l, "t": bb.t, "r": bb.r, "b": bb.b, "origin": str(bb.coord_origin.value)}
            )
            figures.append(FigureData(buf.getvalue(), prov.page_no, bbox, pic.caption_text(doc)))
        return ExtractResult(
            markdown, element_count, len(tables), content_count, self.engine, figures,
            decoratives, page_map, tables,
        )


class _Dispatcher:
    """default_extractor(): routes by suffix; `engine` is the last adapter chosen."""

    def __init__(self, text: Extractor, docling: Extractor) -> None:
        self._text = text
        self._docling = docling
        self.engine = text.engine

    def _pick(self, path) -> Extractor:
        suffix = Path(path).suffix.lower()
        if suffix in TEXT_SUFFIXES:
            return self._text
        if suffix in DOCLING_SUFFIXES:
            return self._docling
        raise NoExtractor(f"no extractor for suffix {suffix!r}")

    def extract(self, path) -> ExtractResult:
        adapter = self._pick(path)
        self.engine = adapter.engine
        return adapter.extract(path)


def default_extractor() -> _Dispatcher:
    return _Dispatcher(TextExtractor(), DoclingExtractor())
