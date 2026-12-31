"""PDF, Word, HTML and EPUB files, read by Docling.

With `structure="docling"` a document is divided by Docling's own headings and chunker.
With `structure="own"` it becomes Markdown, and `titles` and `chunking` divide it.
Text recognition runs only for a PDF that has no text of its own.
"""

from __future__ import annotations

import io
import json
import os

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

PNG_FORMAT = "PNG"
LEFT = "l"
TOP = "t"
RIGHT = "r"
BOTTOM = "b"
ORIGIN = "origin"
RGB_MODE = "RGB"


def _parts(doc, **params) -> list[tuple[object, int | None]]:
    """Every non-empty part of `doc` as Markdown, with the page it starts on.

    Docling's own `export_to_markdown(page_no=n)` walks the whole document for each page,
    which for a long book takes minutes; this walks it once. A part with no page of its own
    is on the page of the part before it."""
    from docling_core.transforms.serializer.markdown import (
        MarkdownDocSerializer,
        MarkdownParams,
    )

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


def _markdown_with_pages(doc) -> tuple[str, list[tuple[int, int]], list[Passage], list[tuple[int, str]]]:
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
    from docling_core.types.doc import TableItem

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


def _picture_class(pic) -> str | None:
    """Top predicted class of a classified PictureItem (pic.meta.classification), else None."""
    cls = pic.meta.classification if pic.meta else None
    if cls is None or not cls.predictions:
        return None
    return cls.get_main_prediction().class_name


# Picture classes dropped as non-content (Docling DocumentFigureClassifier labels).
# Everything else, including "other", unknown, or an unclassified picture, is kept.
DECORATIVE_CLASSES = frozenset({"logo", "icon", "bar_code", "qr_code", "signature", "stamp", "page_thumbnail"})


class DoclingExtractor:
    engine = Engine.DOCLING

    def __init__(
        self, structure: Structure = Structure.DOCLING, model: str | None = None, max_tokens: int = 700
    ) -> None:
        self.structure = Structure(structure)  # raises ValueError for one there is not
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
        from docling.datamodel.accelerator_options import (
            AcceleratorDevice,
            AcceleratorOptions,
        )
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import (
            PdfPipelineOptions,
            TableFormerMode,
        )
        from docling.document_converter import PdfFormatOption

        # Pictures are cut out by PicturePdfPipeline, not by generate_picture_images, which
        # holds every page of the book in memory. do_picture_classification says what each
        # picture is, so that logos and icons can be left out.
        opts = PdfPipelineOptions(images_scale=2.0, do_picture_classification=True)
        # The accurate table mode, always: it is slower, and the other gets cells wrong.
        opts.accelerator_options = AcceleratorOptions(num_threads=os.cpu_count() or 4, device=AcceleratorDevice.AUTO)
        opts.table_structure_options.mode = TableFormerMode.ACCURATE
        from sagerag.ingestion.headings import BookPdfPipeline, PicturePdfPipeline

        # OCR runs only for scanned PDFs, decided per document by _pdf_needs_ocr.
        opts.do_ocr = do_ocr
        if self.structure is Structure.DOCLING:
            opts.heading_hierarchy_options.enabled = True
            pdf = PdfFormatOption(pipeline_options=opts, pipeline_cls=BookPdfPipeline)
        else:
            pdf = PdfFormatOption(pipeline_options=opts, pipeline_cls=PicturePdfPipeline)
        conv = DocumentConverter(format_options={InputFormat.PDF: pdf})
        self._converters[do_ocr] = conv
        return conv

    def extract(self, path) -> ExtractResult:
        from docling_core.types.doc import DocItemLabel

        doc = self._converter_for(_pdf_needs_ocr(path)).convert(str(path)).document
        outline = pdf_outline(path)
        passages, left_out = None, 0
        if self.structure is Structure.DOCLING:
            markdown, page_map, tables = "", None, [t for t in doc.tables if t.label is DocItemLabel.TABLE]
            pages = [(n, text) for n, text in _pages(_parts(doc, traverse_pictures=True)) if text.strip()]
            from sagerag.ingestion.titles import index_pages

            passages, left_out = docling_passages(
                doc, _chunk_tokenizer(self._model, self._max_tokens), index_pages(outline, max(doc.pages, default=0))
            )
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
            img.convert(RGB_MODE).save(buf, format=PNG_FORMAT)
            prov = pic.prov[0]
            bb = prov.bbox
            bbox = json.dumps({LEFT: bb.l, TOP: bb.t, RIGHT: bb.r, BOTTOM: bb.b, ORIGIN: str(bb.coord_origin.value)})
            figures.append(Figure(buf.getvalue(), prov.page_no, bbox, pic.caption_text(doc)))
        return ExtractResult(
            markdown,
            element_count,
            len(tables),
            content_count,
            self.engine,
            figures,
            decoratives,
            page_map,
            [] if passages is not None else tables,
            pages,
            outline,
            passages,
            left_out,
        )
