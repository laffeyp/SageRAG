"""PDF, Word, HTML and EPUB files, read by Docling.

With `structure="docling"` a document is divided by Docling's own headings and chunker.
With `structure="own"` it becomes Markdown, and `titles` and `chunking` divide it.
Text recognition runs only for a PDF that has no text of its own.
"""

from __future__ import annotations

import io
import json
import os
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

from sagerag.document import (
    DecorativeFigure,
    Engine,
    ExtractResult,
    Figure,
    Passage,
    PassageKind,
    Structure,
)
from sagerag.ingestion.passages import _chunk_tokenizer, docling_passages
from sagerag.ingestion.pdf import _pdf_needs_ocr, pdf_outline
from sagerag.ingestion.titles import index_pages

if TYPE_CHECKING:
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter
    from docling_core.transforms.serializer.base import SerializationResult
    from docling_core.types.doc.document import DoclingDocument
    from docling_core.types.doc.items.picture.picture import PictureItem

Parts = list[tuple["SerializationResult", int | None]]  # each part of the Markdown, and the page it starts on

PNG_FORMAT = "PNG"
LEFT = "l"
TOP = "t"
RIGHT = "r"
BOTTOM = "b"
ORIGIN = "origin"
RGB_MODE = "RGB"

# Picture classes dropped as non-content (Docling DocumentFigureClassifier labels).
# Everything else, including "other", unknown, or an unclassified picture, is kept.
DECORATIVE_CLASSES = frozenset({"logo", "icon", "bar_code", "qr_code", "signature", "stamp", "page_thumbnail"})


def _parts(doc: DoclingDocument, *, traverse_pictures: bool = False) -> Parts:
    """Every non-empty part of `doc` as Markdown, with the page it starts on.

    Docling's own `export_to_markdown(page_no=n)` walks the whole document for each page,
    which for a long book takes minutes; this walks it once. A part with no page of its own
    is on the page of the part before it."""
    from docling_core.transforms.serializer.markdown import (
        MarkdownDocSerializer,
        MarkdownParams,
    )

    captured: list[SerializationResult] = []

    class _Capture(MarkdownDocSerializer):
        def serialize_doc(self, *, parts: list[SerializationResult], **kwargs: object) -> SerializationResult:
            captured.extend(parts)
            return super().serialize_doc(parts=parts, **kwargs)

    params = MarkdownParams(include_picture_classification=False, traverse_pictures=traverse_pictures)
    _Capture(doc=doc, params=params).serialize()
    return [(p, next((pr.page_no for sp in p.spans for pr in sp.item.prov), None)) for p in captured if p.text]


def _pages(parts: Parts) -> list[tuple[int, str]]:
    """The text of each page: the parts that start on it."""
    pages: dict[int, list[str]] = {}
    last = None
    for part, page in parts:
        last = page if page is not None else last
        if last is not None:
            pages.setdefault(last, []).append(part.text)
    return [(n, "\n\n".join(t)) for n, t in sorted(pages.items())]


def _markdown_with_pages(
    doc: DoclingDocument,
) -> tuple[str, list[tuple[int, int]], list[Passage], list[tuple[int, str]]]:
    """Serialize `doc`, splitting tables out and recording each part's start page.

    Subclasses docling-core's MarkdownDocSerializer (the class `export_to_markdown`
    uses) to capture the per-part SerializationResults, whose `spans` name the
    DocItems each part came from. The chunkable markdown is the "\\n\\n".join of the
    non-table parts, so a part's start offset is the running sum of len(text) + 2
    and the page map stays exact over the text the chunker sees. Table parts are
    pulled out as passages of their own so a
    table stays one unit rather than split by the chunker or mangled into prose —
    the `MarkdownParams(labels=...)` include-filter does NOT drop tables from the
    serialized text (verified: lifted tables remained inline), so the split is done
    here by skipping table parts in the walk. A part's page is the first provenance
    page of its items; a paragraph Docling merged across a page break takes the
    page it starts on. The fourth value is the text of each page, tables included,
    made of the parts that start on it.
    """
    from docling_core.types.doc.items.table.table import TableItem

    parts = _parts(doc)
    texts: list[str] = []
    page_map: list[tuple[int, int]] = []
    tables: list[Passage] = []
    offset = 0
    last_page = None
    for part, page in parts:
        if any(isinstance(sp.item, TableItem) for sp in part.spans):
            tables.append(Passage(part.text, page=page, kind=PassageKind.TABLE))
            continue
        if page is not None and page != last_page:
            page_map.append((offset, page))
            last_page = page
        texts.append(part.text)
        offset += len(part.text) + 2
    return "\n\n".join(texts), page_map, tables, _pages(parts)


def _picture_class(pic: PictureItem) -> str | None:
    """Top predicted class of a classified PictureItem (pic.meta.classification), else None."""
    cls = pic.meta.classification if pic.meta else None
    if cls is None or not cls.predictions:
        return None
    return cls.get_main_prediction().class_name


def _element_count(doc: DoclingDocument) -> int:
    """Every item of the document tree: text, headings, list items, tables, pictures, code, formulas."""
    return sum(1 for _ in doc.iterate_items())


def _figure(pic: PictureItem, doc: DoclingDocument) -> Figure | None:
    """The picture as a Figure; None when it has no image or no place on a page."""
    img = pic.get_image(doc)
    if img is None or not pic.prov:
        return None
    buf = io.BytesIO()
    img.convert(RGB_MODE).save(buf, format=PNG_FORMAT)
    prov = pic.prov[0]
    bb = prov.bbox
    bbox = json.dumps({LEFT: bb.l, TOP: bb.t, RIGHT: bb.r, BOTTOM: bb.b, ORIGIN: str(bb.coord_origin.value)})
    return Figure(buf.getvalue(), prov.page_no, bbox, pic.caption_text(doc))


def _pictures(doc: DoclingDocument) -> tuple[list[Figure], list[DecorativeFigure], int]:
    """The content figures, the decorative ones, and how many content pictures there are. One
    with no image is counted and not kept, and the build reports the gap."""
    figures: list[Figure] = []
    decoratives: list[DecorativeFigure] = []
    content_count = 0
    for pic in doc.pictures:
        cls = _picture_class(pic)
        if cls is not None and cls in DECORATIVE_CLASSES:
            decoratives.append(DecorativeFigure(pic.prov[0].page_no if pic.prov else 0, cls))
            continue
        content_count += 1
        figure = _figure(pic, doc)
        if figure is not None:
            figures.append(figure)
    return figures, decoratives, content_count


def _pdf_options(*, do_ocr: bool, headings: bool) -> PdfPipelineOptions:
    """How Docling reads a PDF. With `headings` it also ranks the headings."""
    from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
    from docling.datamodel.pipeline_options import PdfPipelineOptions, TableFormerMode, TableStructureOptions

    # Pictures are cut out by PicturePdfPipeline, not by generate_picture_images, which
    # holds every page of the book in memory. do_picture_classification says what each
    # picture is, so that logos and icons can be left out.
    options = PdfPipelineOptions(images_scale=2.0, do_picture_classification=True)
    options.accelerator_options = AcceleratorOptions(num_threads=os.cpu_count() or 4, device=AcceleratorDevice.AUTO)
    # The accurate table mode, always: it is slower, and the other gets cells wrong.
    options.table_structure_options = TableStructureOptions(mode=TableFormerMode.ACCURATE)
    # OCR runs only for scanned PDFs, decided per document by _pdf_needs_ocr.
    options.do_ocr = do_ocr
    if headings:
        options.heading_hierarchy_options.enabled = True
    return options


def _new_converter(structure: Structure, *, do_ocr: bool) -> DocumentConverter:
    try:
        from docling.document_converter import DocumentConverter
    except ImportError as exc:
        raise ImportError(
            "DoclingExtractor needs the 'docling' package. Install it with: pip install docling"
        ) from exc
    from docling.datamodel.base_models import InputFormat
    from docling.document_converter import PdfFormatOption

    from sagerag.ingestion.headings import BookPdfPipeline, PicturePdfPipeline

    by_docling = structure is Structure.DOCLING
    pdf = PdfFormatOption(
        pipeline_options=_pdf_options(do_ocr=do_ocr, headings=by_docling),
        pipeline_cls=BookPdfPipeline if by_docling else PicturePdfPipeline,
    )
    return DocumentConverter(format_options={InputFormat.PDF: pdf})


class DoclingExtractor:
    engine = Engine.DOCLING

    def __init__(
        self, structure: Structure = Structure.DOCLING, model: str | None = None, max_tokens: int = 700
    ) -> None:
        """`model` and `max_tokens` size Docling's passages."""
        self.structure = Structure(structure)  # raises ValueError for one there is not
        self._model, self._max_tokens = model, max_tokens
        self._converters: dict[bool, DocumentConverter] = {}  # keyed by do_ocr

    def extract(self, path: Path) -> ExtractResult:
        doc = self._converter_for(do_ocr=_pdf_needs_ocr(path)).convert(str(path)).document
        outline = pdf_outline(path)
        if self.structure is Structure.DOCLING:
            body = self._cut_by_docling(doc, outline)
        else:
            body = self._as_markdown(doc)
        figures, decoratives, content_count = _pictures(doc)
        return replace(
            body, figures=figures, decoratives=decoratives, figure_count=content_count, outline=outline
        )

    def _converter_for(self, *, do_ocr: bool) -> DocumentConverter:
        """One converter for each way of reading, kept: loading its models takes seconds."""
        if do_ocr not in self._converters:
            self._converters[do_ocr] = _new_converter(self.structure, do_ocr=do_ocr)
        return self._converters[do_ocr]

    def _cut_by_docling(self, doc: DoclingDocument, outline: list[tuple[int, str, int]]) -> ExtractResult:
        """The text of a document that Docling cuts into passages; figures and outline not yet in."""
        from docling_core.types.doc.labels import DocItemLabel

        table_count = sum(1 for t in doc.tables if t.label is DocItemLabel.TABLE)
        pages = [(n, text) for n, text in _pages(_parts(doc, traverse_pictures=True)) if text.strip()]
        tokenizer = _chunk_tokenizer(self._model, self._max_tokens)
        passages, left_out = docling_passages(doc, tokenizer, index_pages(outline, max(doc.pages, default=0)))
        return ExtractResult(
            "",
            _element_count(doc),
            table_count,
            0,
            self.engine,
            pages=pages,
            passages=passages,
            left_out=left_out,
        )

    def _as_markdown(self, doc: DoclingDocument) -> ExtractResult:
        """The text of a document that the build cuts itself; figures and outline not yet in."""
        markdown, page_map, tables, pages = _markdown_with_pages(doc)
        return ExtractResult(
            markdown,
            _element_count(doc),
            len(tables),
            0,
            self.engine,
            page_map=page_map,
            tables=tables,
            pages=pages,
        )
