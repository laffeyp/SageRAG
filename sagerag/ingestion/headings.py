"""Three things Docling's heading step does not do.

Docling sets heading levels from the PDF's bookmarks, then numbering, then font. When a
bookmark names a line that Docling took for a list item, it makes that line a heading.

1. It does not look at lines it took for running page headers, so a chapter title set
   like one is lost, and the text under it is filed under the chapter before. (Design
   Patterns, PDF page 227: "PROXY".) Here page headers are treated as Docling treats
   list items, with Docling's own matching.
2. It ranks the headings bookmarks name and the headings they do not on two separate
   scales, so a figure caption set large can stand above a chapter. The bookmarks are the
   document's own tree (ISO 32000-1, 12.3.3), so a heading they do not name belongs under
   the last one they do.
3. It ranks a heading inside a picture like any other, and a label in a diagram then
   stands over the text after it. A picture is not a section: its words are kept, as text.

This uses private names of docling 2.156.0, whose matching it has to share.
"""

from __future__ import annotations

from docling.datamodel.document import ConversionResult
from docling.datamodel.pipeline_options import ThreadedPdfPipelineOptions
from docling.models.stages.heading_hierarchy.heading_hierarchy_model import (
    HeadingHierarchyModel,
    _infer_from_bookmarks,
    _item_page_and_top,
    _match_score,
    _norm,
)
from docling.pipeline.standard_pdf_pipeline import StandardPdfPipeline
from docling.utils.pdf_outline import _PdfOutlineItem
from docling_core.types.doc.common.content_layer import ContentLayer
from docling_core.types.doc.common.reference import ImageRef
from docling_core.types.doc.document import DoclingDocument
from docling_core.types.doc.items.text import ListItem, SectionHeaderItem, TextItem
from docling_core.types.doc.labels import DocItemLabel
from docling_core.types.doc.page import SegmentedPdfPage


def _replace(document: DoclingDocument, old: TextItem, text: str) -> SectionHeaderItem:
    """Put a heading where `old` stands, in the same place in the document."""
    heading = SectionHeaderItem(
        self_ref=old.self_ref,
        parent=old.parent,
        content_layer=ContentLayer.BODY,
        prov=old.prov,
        orig=old.orig,
        text=text,
        level=1,
    )
    document.replace_item(new_item=heading, old_item=old)
    return heading


class BookHeadings(HeadingHierarchyModel):
    def assign_heading_levels(
        self,
        document: DoclingDocument,
        parsed_pages: dict[int, SegmentedPdfPage] | None = None,
        outline: list[_PdfOutlineItem] | None = None,
    ) -> DoclingDocument:
        if self.options.use_bookmarks and outline:
            self.restore(document, outline)
        document = super().assign_heading_levels(document, parsed_pages=parsed_pages, outline=outline)
        named = _infer_from_bookmarks(document, outline or [], self.options, self._lexicon)
        self.flatten_pictures(document, named)
        self.nest(document, named)
        return document

    def flatten_pictures(self, document: DoclingDocument, named: dict[int, int]) -> None:
        """Make plain text of the headings inside pictures, but for those a bookmark names."""
        for picture in document.pictures:
            inside = [
                i
                for i, _ in document.iterate_items(root=picture, traverse_pictures=True)
                if isinstance(i, SectionHeaderItem) and id(i) not in named
            ]
            for old in inside:
                document.replace_item(
                    old_item=old,
                    new_item=TextItem(
                        self_ref=old.self_ref,
                        parent=old.parent,
                        content_layer=old.content_layer,
                        label=DocItemLabel.TEXT,
                        prov=old.prov,
                        orig=old.orig,
                        text=old.text,
                    ),
                )

    def nest(self, document: DoclingDocument, named: dict[int, int]) -> None:
        """Put every heading the bookmarks do not name under the last one they do, keeping
        the order of rank among such headings."""
        headings = [i for i, _ in document.iterate_items(traverse_pictures=True) if isinstance(i, SectionHeaderItem)]
        ranks = {level: n for n, level in enumerate(sorted({h.level for h in headings if id(h) not in named}), 1)}
        above = 0
        for heading in headings:
            if id(heading) in named:
                above = heading.level
            elif above:
                heading.level = min(self.options.max_level, above + ranks[heading.level])

    def restore(self, document: DoclingDocument, outline: list[_PdfOutlineItem]) -> list[str]:
        """Turn a page header into a heading when a bookmark names it on that page and
        nothing in the text does. Returns the titles restored."""
        in_text: dict[int | None, list[TextItem]] = {}
        headers: dict[int | None, list[tuple[TextItem, float | None]]] = {}
        for item in document.texts:
            # Docling types this for headings and list items; it reads only `prov`, which every text has.
            page, top = _item_page_and_top(item, document)  # type: ignore[arg-type]
            if isinstance(item, (SectionHeaderItem, ListItem)):
                in_text.setdefault(page, []).append(item)
            elif item.label == DocItemLabel.PAGE_HEADER:
                headers.setdefault(page, []).append((item, top))
        limit = self.options.bookmark_match_threshold
        restored = []
        for mark in outline:
            title = (mark.title or "").strip()
            if not title or mark.page_no is None:
                continue

            def score(text: str) -> float:
                return _match_score(text, title, self._lexicon)

            if any(score(i.text) >= limit for i in in_text.get(mark.page_no, [])):
                continue
            # The title alone beats the running header that repeats it ("PROXY 207").
            found = max(headers.get(mark.page_no, []), key=lambda h: (score(h[0].text), h[1] or 0), default=None)
            if found is None or score(found[0].text) < limit:
                continue
            old = found[0]
            text = old.text if _norm(old.text) == _norm(title) else title  # without a page number
            heading = _replace(document, old, text)
            headers[mark.page_no].remove(found)
            in_text.setdefault(mark.page_no, []).append(heading)
            restored.append(title)
        return restored


class PicturePdfPipeline(StandardPdfPipeline):
    """Docling's pipeline, cutting each picture from its own page.

    `generate_picture_images` does the same, but holds an image of every page of the book in
    memory until the last: 25 GB for 1,313 pages, against 17 GB this way."""

    def _assemble_document(self, conv_res: ConversionResult) -> ConversionResult:
        conv_res = super()._assemble_document(conv_res)
        pages = {p.page_no: p for p in conv_res.pages}
        scale = self.pipeline_options.images_scale
        for picture in conv_res.document.pictures:
            page = pages.get(picture.prov[0].page_no) if picture.prov else None
            image = page.get_image(scale=scale, cropbox=picture.prov[0].bbox) if page else None
            if image is not None:
                picture.image = ImageRef.from_pil(image, dpi=int(72 * scale))
        return conv_res


class BookPdfPipeline(PicturePdfPipeline):
    """Docling's standard PDF pipeline, with the heading step above in place of its own."""

    def __init__(self, pipeline_options: ThreadedPdfPipelineOptions) -> None:
        super().__init__(pipeline_options)
        self.heading_hierarchy_model = BookHeadings(options=pipeline_options.heading_hierarchy_options)
