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

A Docling book is read one of two ways (`structure`). "docling", the default, keeps
Docling's own structure: its heading levels, its chunker, its labels. "own" flattens the
document to Markdown and leaves the build to find the structure again (sagerag/titles.py).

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
STRUCTURES = ("docling", "own")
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


@dataclass
class Passage:
    """One passage as Docling's chunker cut it."""

    text: str
    headings: tuple[str, ...]  # the headings it falls under, outermost first
    page: int | None
    kind: str  # paragraph | table | code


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


def _parts(doc, **params) -> list[tuple[object, int | None]]:
    """Every non-empty part of `doc` as Markdown, with the page it starts on.

    Docling's own `export_to_markdown(page_no=n)` walks the whole document for each page,
    which for a long book takes minutes; this walks it once. A part with no page of its own
    is on the page of the part before it."""
    from docling_core.transforms.serializer.markdown import MarkdownDocSerializer, MarkdownParams

    captured: list = []

    class _Capture(MarkdownDocSerializer):
        def serialize_doc(self, *, parts, **kwargs):
            captured.extend(parts)
            return super().serialize_doc(parts=parts, **kwargs)

    _Capture(doc=doc, params=MarkdownParams(include_picture_classification=False, **params)).serialize()
    return [(p, next((pr.page_no for sp in p.spans for pr in sp.item.prov), None)) for p in captured if p.text]


def _pages(parts) -> list[tuple[int, str]]:
    """The text of each page: the parts that start on it."""
    pages: dict[int, list[str]] = {}
    last = None
    for part, page in parts:
        last = page if page is not None else last
        if last is not None:
            pages.setdefault(last, []).append(part.text)
    return [(n, "\n\n".join(t)) for n, t in sorted(pages.items())]


def _markdown_with_pages(doc) -> tuple[str, list[tuple[int, int]], list["TableData"], list[tuple[int, str]]]:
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
    page it starts on. The fourth value is the text of each page, tables included,
    made of the parts that start on it.
    """
    from docling_core.types.doc import TableItem

    parts = _parts(doc)
    texts: list[str] = []
    page_map: list[tuple[int, int]] = []
    tables: list[TableData] = []
    offset = 0
    last_page = None
    for part, page in parts:
        if any(isinstance(getattr(sp, "item", None), TableItem) for sp in part.spans):
            tables.append(TableData(part.text, page if page is not None else 0, ""))
            continue
        if page is not None and page != last_page:
            page_map.append((offset, page))
            last_page = page
        texts.append(part.text)
        offset += len(part.text) + 2
    return "\n\n".join(texts), page_map, tables, _pages(parts)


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


def pdf_outline(path) -> list[tuple[int, str, int]]:
    """The PDF's own outline as (level, title, page_no from 1). [] for a file that
    is not a PDF, has no outline, or cannot be read."""
    if not str(path).lower().endswith(".pdf"):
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
    except Exception:  # an outline is a help, never a reason to fail the document
        return []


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


def _chunk_tokenizer(model: str | None, max_tokens: int):
    """Docling's tokenizer for the embedding model, so a passage is measured in the tokens
    that will be embedded; cl100k_base when the model has no Hugging Face tokenizer."""
    if model:
        try:
            from docling_core.transforms.chunker.tokenizer.huggingface import HuggingFaceTokenizer

            return HuggingFaceTokenizer.from_pretrained(model_name=model, max_tokens=max_tokens)
        except Exception:  # not a Hugging Face model (an Ollama name, a stub)
            pass
    import tiktoken
    from docling_core.transforms.chunker.tokenizer.openai import OpenAITokenizer

    return OpenAITokenizer(tokenizer=tiktoken.get_encoding("cl100k_base"), max_tokens=max_tokens)


SHORT_PASSAGE = 25  # tokens; below this a passage says too little to be found or used alone


def join_short(passages: list[Passage], tokenizer) -> list[Passage]:
    """Join each short passage to the one before or after it, where the two belong together.

    Docling's chunker joins neighbors only under the same headings, so a one-line section
    ("Also Known As": "Policy") always stands alone. Two passages belong together when they
    share a parent heading, or when one is the text of the other's parent section. The
    joined passage falls under what they share, and each part keeps its own heading in its
    text."""
    limit = tokenizer.get_max_tokens()
    out = list(passages)
    sizes = [tokenizer.count_tokens(p.text) for p in out]

    def joined(short: int, other: int) -> Passage | None:
        mine, theirs = out[short].headings, out[other].headings
        shared = 0
        while shared < min(len(mine), len(theirs)) and mine[shared] == theirs[shared]:
            shared += 1
        belong = shared and len(mine) - shared <= 1 and (len(theirs) - shared <= 1 or shared == len(mine))
        if not belong:
            return None
        a, b = out[min(short, other)], out[max(short, other)]
        text = "\n".join("\n".join((*p.headings[shared:], p.text)) for p in (a, b))
        if tokenizer.count_tokens("\n".join((*mine[:shared], text))) > limit:
            return None
        page = a.page if a.page is not None else b.page
        return Passage(text, mine[:shared], page, a.kind if a.kind == b.kind else "paragraph")

    i = 0
    while i < len(out):
        if sizes[i] < SHORT_PASSAGE:
            for j in sorted((j for j in (i - 1, i + 1) if 0 <= j < len(out)), key=lambda j: sizes[j]):
                both = joined(i, j)
                if both is not None:
                    i = min(i, j)
                    out[i:i + 2], sizes[i:i + 2] = [both], [tokenizer.count_tokens(both.text)]
                    break
            else:
                i += 1
        else:
            i += 1
    return out


def docling_passages(doc, tokenizer, skip_pages=frozenset()) -> tuple[list[Passage], int]:
    """Cut `doc` with Docling's HybridChunker. Returns the passages, and how many contents or
    index items were left out: what Docling labels `document_index`, what stands directly
    under a Contents heading, and what lies on `skip_pages`."""
    from docling_core.transforms.chunker.hierarchical_chunker import (
        ChunkingDocSerializer,
        ChunkingSerializerProvider,
    )
    from docling_core.transforms.chunker.hybrid_chunker import HybridChunker
    from docling_core.transforms.serializer.markdown import MarkdownTableSerializer
    from docling_core.types.doc import DocItemLabel

    from sagerag.titles import is_contents

    # traverse_pictures keeps the words inside a picture. In a book laid out as pictures
    # (Head First Design Patterns) they are a third of the text.
    # include_picture_classification would write what kind of picture it is ("Flow chart")
    # into the text, as if the book said so.
    params = ChunkingDocSerializer.model_fields["params"].default
    labels = params.labels - {DocItemLabel.DOCUMENT_INDEX}

    class Provider(ChunkingSerializerProvider):
        def get_serializer(self, doc):
            return ChunkingDocSerializer(doc=doc, table_serializer=MarkdownTableSerializer(),
                                         params=params.model_copy(update={
                                             "labels": labels, "traverse_pictures": True,
                                             "include_picture_classification": False}))

    left_out = sum(i.label == DocItemLabel.DOCUMENT_INDEX for i, _ in doc.iterate_items())
    out = []
    for chunk in HybridChunker(tokenizer=tokenizer, serializer_provider=Provider()).chunk(doc):
        items = chunk.meta.doc_items
        page = next((p.page_no for i in items for p in i.prov), None)
        headings = tuple(chunk.meta.headings or ())
        if page in skip_pages or (headings and is_contents(headings[-1])):
            left_out += 1
            continue
        kinds = {i.label for i in items}
        kind = "table" if kinds == {DocItemLabel.TABLE} else "code" if kinds == {DocItemLabel.CODE} else "paragraph"
        out.append(Passage(chunk.text, headings, page, kind))
    return join_short(out, tokenizer), left_out


class DoclingExtractor:
    engine = "docling"

    def __init__(self, structure: str = "docling", model: str | None = None, max_tokens: int = 700) -> None:
        if structure not in STRUCTURES:
            raise ValueError(f"structure must be one of {STRUCTURES}, got {structure!r}")
        self.structure = structure
        self._model, self._max_tokens = model, max_tokens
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

        # Pictures are cut out by PicturePdfPipeline, not by generate_picture_images, which
        # holds every page of the book in memory. do_picture_classification labels each picture (logo, icon, chart, ...) so
        # decoratives can be dropped before captioning.
        opts = PdfPipelineOptions(
            images_scale=2.0, do_picture_classification=True
        )
        # Parameters inspected from installed docling source (WORKING_AGREEMENT bridge
        # note): threads sized to the host, device auto, table mode ACCURATE always —
        # a correctness tool, not a speed one (user, 2026-12-08); never the fast button.
        opts.accelerator_options = AcceleratorOptions(
            num_threads=os.cpu_count() or 4, device=AcceleratorDevice.AUTO
        )
        opts.table_structure_options.mode = TableFormerMode.ACCURATE
        from sagerag.docling_headings import BookPdfPipeline, PicturePdfPipeline

        # OCR runs only for scanned PDFs, decided per document by _pdf_needs_ocr.
        opts.do_ocr = do_ocr
        if self.structure == "docling":
            opts.heading_hierarchy_options.enabled = True
            pdf = PdfFormatOption(pipeline_options=opts, pipeline_cls=BookPdfPipeline)
        else:
            pdf = PdfFormatOption(pipeline_options=opts, pipeline_cls=PicturePdfPipeline)
        conv = DocumentConverter(format_options={InputFormat.PDF: pdf})
        self._converters[do_ocr] = conv
        return conv

    def extract(self, path) -> ExtractResult:
        doc = self._converter_for(_pdf_needs_ocr(path)).convert(str(path)).document
        outline = pdf_outline(path)
        passages, left_out = None, 0
        if self.structure == "docling":
            markdown, page_map, tables = "", None, [t for t in doc.tables if t.label.value == "table"]
            pages = [(n, text) for n, text in _pages(_parts(doc, traverse_pictures=True)) if text.strip()]
            from sagerag.titles import index_pages

            passages, left_out = docling_passages(
                doc, _chunk_tokenizer(self._model, self._max_tokens),
                index_pages(outline, max(doc.pages, default=0)))
        else:
            markdown, page_map, tables, pages = _markdown_with_pages(doc)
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
            decoratives, page_map, [] if passages is not None else tables, pages, outline,
            passages, left_out,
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


def default_extractor(structure: str = "docling", model: str | None = None, max_tokens: int = 700) -> _Dispatcher:
    """`model` and `max_tokens` size Docling's passages; see DoclingExtractor."""
    return _Dispatcher(TextExtractor(), DoclingExtractor(structure, model, max_tokens))
