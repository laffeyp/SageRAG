"""Four things Docling's heading step does not do.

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
4. It makes no heading for a bookmark whose title it read as a table or as plain text, or did
   not read, and the chapter stays under the one before. The title is put in as a heading on
   the bookmark's page, and headings that are pieces of it ("Chapter 2") become text.

This uses private names of docling 2.156.0, whose matching it has to share.
"""

from __future__ import annotations

import re
from typing import NamedTuple

from docling.datamodel.document import ConversionResult
from docling.datamodel.pipeline_options import ThreadedPdfPipelineOptions
from docling.models.stages.heading_hierarchy.heading_hierarchy_model import (
    HeadingHierarchyModel,
    _infer_from_bookmarks,
    _item_page_and_top,
    _match_score,
    _norm,
)
from docling.models.stages.heading_hierarchy.numbering_lexicon import KeywordLexicon
from docling.pipeline.standard_pdf_pipeline import StandardPdfPipeline
from docling.utils.pdf_outline import _PdfOutlineItem
from docling_core.types.doc.base import BoundingBox, CoordOrigin
from docling_core.types.doc.common.content_layer import ContentLayer
from docling_core.types.doc.common.reference import ImageRef, ProvenanceItem
from docling_core.types.doc.document import DoclingDocument
from docling_core.types.doc.items.node import DocItem, NodeItem
from docling_core.types.doc.items.picture.picture import PictureItem
from docling_core.types.doc.items.table.table import TableItem
from docling_core.types.doc.items.text import ListItem, SectionHeaderItem, TextItem
from docling_core.types.doc.labels import DocItemLabel
from docling_core.types.doc.page import SegmentedPdfPage

WORD = re.compile(r"\w+")


class Bookmark(NamedTuple):
    title: str
    page: int
    y_top: float | None  # how far down the page it points, when it says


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


def _as_text(document: DoclingDocument, heading: SectionHeaderItem) -> None:
    """Make plain text of a heading, in the same place in the document."""
    document.replace_item(
        old_item=heading,
        new_item=TextItem(
            self_ref=heading.self_ref,
            parent=heading.parent,
            content_layer=heading.content_layer,
            label=DocItemLabel.TEXT,
            prov=heading.prov,
            orig=heading.orig,
            text=heading.text,
        ),
    )


def _on_page(item: TextItem, page: int) -> bool:
    return bool(item.prov) and item.prov[0].page_no == page


def _is_run(part: tuple[str, ...], whole: tuple[str, ...]) -> bool:
    """True when `part` is a shorter run of the words of `whole`."""
    size = len(part)
    return size < len(whole) and any(whole[i : i + size] == part for i in range(len(whole) - size + 1))


def _before(document: DoclingDocument, item: NodeItem) -> NodeItem:
    """The node to put a heading before so that it stands before `item`: the picture or table
    that holds it, or the group it opens."""
    outer = node = item
    while node.parent is not None and node.parent.cref != document.body.self_ref:
        parent = node.parent.resolve(document)
        opens = outer is node and parent.children[0] == node.get_ref()
        if opens or isinstance(parent, (PictureItem, TableItem)):
            outer = parent
        node = parent
    return outer


def _order(document: DoclingDocument) -> dict[int, int]:
    """The place of every node in reading order, by identity."""
    nodes = document.iterate_items(with_groups=True, traverse_pictures=True)
    return {id(node): n for n, (node, _) in enumerate(nodes)}


def _first_place(
    document: DoclingDocument, mark: Bookmark, order: dict[int, int], floor: int
) -> NodeItem | None:
    """The first node after `floor` that is on the bookmark's page and ends below where it
    points, else the first on a later page. None when there is neither."""
    later = None
    for item, _ in document.iterate_items():
        if not isinstance(item, DocItem) or not item.prov or item.prov[0].page_no < mark.page:
            continue
        prov = item.prov[0]
        node = _before(document, item)
        if order[id(node)] <= floor:
            continue
        if prov.page_no > mark.page:
            later = later or node
        elif mark.y_top is None:
            return node
        elif prov.bbox.to_top_left_origin(document.pages[prov.page_no].size.height).b > mark.y_top:
            return node
    return later


class _Titles:
    """Puts in the headings the bookmarks of a document name and it lacks, one bookmark after
    another. A heading matches as `restore` matches."""

    def __init__(
        self, document: DoclingDocument, outline: list[_PdfOutlineItem], lexicon: KeywordLexicon, limit: float
    ) -> None:
        self._document = document
        self._lexicon = lexicon
        self._limit = limit  # the score from which a heading matches a title
        self._marks = [
            Bookmark(title, m.page_no, m.y_top)
            for m in outline
            if (title := (m.title or "").strip()) and m.page_no is not None
        ]
        self._done: list[tuple[int, TextItem]] = []  # page and heading of each bookmark passed
        self._added: list[SectionHeaderItem] = []

    def put_in(self) -> list[str]:
        """Returns the titles put in."""
        for n, mark in enumerate(self._marks):
            heading = self._heading_of(n)
            if heading is None:
                for piece in self._pieces(n):
                    if not self._is_anothers(piece, n):
                        _as_text(self._document, piece)
                heading = self._new_heading(n)
                self._added.append(heading)
            self._done.append((mark.page, heading))
        return [h.text for h in self._added]

    def _words(self, text: str) -> set[tuple[str, ...]]:
        """The words of `text`, with and without its numbering."""
        return {tuple(WORD.findall(_norm(t))) for t in (text, self._lexicon.strip_marker(text))} - {()}

    def _pieces(self, n: int) -> list[SectionHeaderItem]:
        """The headings on the page of bookmark `n` that are only a piece of its title."""
        mark = self._marks[n]
        whole = self._words(mark.title)
        out = []
        for item in self._document.texts:
            if not isinstance(item, SectionHeaderItem) or not _on_page(item, mark.page):
                continue
            words = self._words(item.text)
            if not words & whole and any(_is_run(part, w) for part in words for w in whole):
                out.append(item)
        return out

    def _is_anothers(self, heading: SectionHeaderItem, n: int) -> bool:
        """True for the heading of an earlier bookmark, and one that another bookmark of the page
        of bookmark `n` names in full."""
        page, words = self._marks[n].page, self._words(heading.text)
        return any(heading is h for _, h in self._done) or any(
            m.page == page and words & self._words(m.title) for m in self._marks
        )

    def _heading_of(self, n: int) -> TextItem | None:
        """The heading or list item on its page that bookmark `n` matches; the best and nearest
        of several. None when there is none."""
        mark = self._marks[n]
        pieces = self._pieces(n)
        split = pieces if len(pieces) >= 2 else []  # a title read as several headings
        best: TextItem | None = None
        best_rank = (0.0, 0.0)  # the score, then the nearness
        for item in self._document.texts:
            if not isinstance(item, (SectionHeaderItem, ListItem)) or not _on_page(item, mark.page):
                continue
            if any(item is p for p in split):
                continue
            score = _match_score(item.text, mark.title, self._lexicon)
            if score < self._limit:
                continue
            # A heading put in for one bookmark is no match for another title.
            if any(item is h for h in self._added) and not self._words(item.text) & self._words(mark.title):
                continue
            top = _item_page_and_top(item, self._document)[1]
            far = abs(top - mark.y_top) if top is not None and mark.y_top is not None else 0.0
            if best is None or (score, -far) > best_rank:
                best, best_rank = item, (score, -far)
        return best

    def _new_heading(self, n: int) -> SectionHeaderItem:
        """A heading for bookmark `n`, after those of the earlier bookmarks and before any
        that a later bookmark of its page already has."""
        mark = self._marks[n]
        order = _order(self._document)
        floor = max((order.get(id(h), -1) for page, h in self._done if page <= mark.page), default=-1)
        anchor = _first_place(self._document, mark, order, floor)
        for m in range(n + 1, len(self._marks)):
            later = self._heading_of(m) if self._marks[m].page == mark.page else None
            if later is None:
                continue
            node = _before(self._document, later)
            if order.get(id(node), -1) > floor and (anchor is None or order[id(anchor)] > order[id(node)]):
                anchor = node
        top = mark.y_top or 0.0
        # No width, so that no line of the page is read as this heading's.
        box = BoundingBox(l=0, t=top, r=0, b=top, coord_origin=CoordOrigin.TOPLEFT)
        prov = ProvenanceItem(page_no=mark.page, bbox=box, charspan=(0, len(mark.title)))
        heading: SectionHeaderItem = (
            self._document.add_heading(mark.title, prov=prov)
            if anchor is None
            else self._document.insert_heading(sibling=anchor, text=mark.title, prov=prov, after=False)
        )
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
            _Titles(document, outline, self._lexicon, self.options.bookmark_match_threshold).put_in()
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
                _as_text(document, old)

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
