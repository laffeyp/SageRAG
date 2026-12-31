"""Titles Docling filed as page headers, and passages cut by its chunker (sprint 046).
Documents are made by hand; no model runs."""
import pytest

pytest.importorskip("docling")

from docling.datamodel.pipeline_options import HeadingHierarchyOptions  # noqa: E402
from docling.utils.pdf_outline import _PdfOutlineItem as Mark  # noqa: E402
from docling_core.types.doc import (  # noqa: E402
    BoundingBox,
    ContentLayer,
    DocItemLabel,
    DoclingDocument,
    ProvenanceItem,
    Size,
)
from docling_core.types.doc.document import TableCell, TableData  # noqa: E402

from sagerag.ingestion.docling import _markdown_with_pages  # noqa: E402
from sagerag.ingestion.document import Passage  # noqa: E402
from sagerag.ingestion.headings import BookHeadings  # noqa: E402
from sagerag.ingestion.passages import _chunk_tokenizer, docling_passages, join_short  # noqa: E402
from sagerag.ingestion.titles import index_pages  # noqa: E402


def at(page, top):
    return ProvenanceItem(page_no=page, bbox=BoundingBox(l=0, r=100, t=top, b=top - 10), charspan=(0, 1))


def book():
    d = DoclingDocument(name="b")
    for n in (1, 2, 3):
        d.add_page(n, Size(width=100, height=700))

    def header(text, page, top):
        d.add_text(DocItemLabel.PAGE_HEADER, text, prov=at(page, top), content_layer=ContentLayer.FURNITURE)
    d.add_heading("Flyweight", prov=at(1, 600))
    d.add_text(DocItemLabel.TEXT, "Shares many small objects.", prov=at(1, 500))
    header("PROXY 207", 2, 650), header("PROXY", 2, 600)
    d.add_heading("Intent", prov=at(2, 550))
    d.add_text(DocItemLabel.TEXT, "A stand-in for another object.", prov=at(2, 500))
    header("PROXY 208", 3, 650)
    toc = TableData(num_rows=1, num_cols=1, table_cells=[TableCell(
        text="Proxy 207", start_row_offset_idx=0, end_row_offset_idx=1, start_col_offset_idx=0, end_col_offset_idx=1)])
    d.add_table(toc, prov=at(3, 400), label=DocItemLabel.DOCUMENT_INDEX)
    d.add_text(DocItemLabel.TEXT, "Last words.", prov=at(3, 300))
    return d


MARKS = [Mark(title="Flyweight", level=0, page_no=1), Mark(title="Proxy", level=0, page_no=2)]


def test_a_title_filed_as_a_page_header_is_restored():
    d, model = book(), BookHeadings(HeadingHierarchyOptions(enabled=True))
    assert model.restore(d, MARKS) == ["Proxy"]
    texts = [t.text for t in d.texts if t.label == DocItemLabel.SECTION_HEADER]
    assert texts.count("PROXY") == 1 and "PROXY 207" not in texts  # the title, not the running header
    assert model.restore(d, MARKS) == []  # it is in the text now


def test_a_running_header_that_holds_the_title_gives_the_title_without_its_page_number():
    d = book()
    BookHeadings(HeadingHierarchyOptions(enabled=True)).restore(d, [Mark(title="Proxy", level=0, page_no=3)])
    assert [t.text for t in d.texts if t.label == DocItemLabel.SECTION_HEADER and t.prov[0].page_no == 3] == ["Proxy"]


def test_a_page_header_no_bookmark_names_stays_one():
    d = book()
    assert BookHeadings(HeadingHierarchyOptions(enabled=True)).restore(d, [Mark(title="Bridge", level=0, page_no=2)]) == []


def test_passages_carry_their_headings_and_leave_contents_out():
    d = book()
    BookHeadings(HeadingHierarchyOptions(enabled=True)).restore(d, MARKS)
    for t in d.texts:
        if t.label == DocItemLabel.SECTION_HEADER and t.text == "Intent":
            t.level = 2
    passages, left_out = docling_passages(d, _chunk_tokenizer(None, 200))
    found = {p.text: (p.headings, p.page) for p in passages}
    assert found["Shares many small objects."] == (("Flyweight",), 1)
    assert any("A stand-in for another object." in t and h[:2] == ("PROXY", "Intent") for t, (h, _) in found.items())
    assert left_out == 1 and not any("Proxy 207" in p.text for p in passages)
    assert not any(p.page == 3 for p in docling_passages(d, _chunk_tokenizer(None, 200), frozenset({3}))[0])


def test_pages_the_bookmarks_call_the_index():
    outline = [(0, "Contents", 5), (0, "Part I", 9), (1, "Index structures", 40), (0, "Index", 95)]
    assert index_pages(outline, 100) == frozenset(range(95, 101))


def test_a_first_chapter_filed_under_contents_is_kept():
    d = DoclingDocument(name="b")
    d.add_page(1, Size(width=100, height=700))
    d.add_heading("Contents", level=1, prov=at(1, 600))
    d.add_text(DocItemLabel.TEXT, "Foreword, Preface", prov=at(1, 550))
    d.add_heading("Chapter 1 Introduction", level=2, prov=at(1, 500))
    d.add_text(DocItemLabel.TEXT, "Software design as taught today.", prov=at(1, 450))
    passages, left_out = docling_passages(d, _chunk_tokenizer(None, 200))
    assert [p.text for p in passages] == ["Software design as taught today."] and left_out == 1


def test_words_inside_a_picture_are_kept():
    d = DoclingDocument(name="b")
    d.add_page(1, Size(width=100, height=700))
    d.add_heading("Ducks", prov=at(1, 600))
    picture = d.add_picture(prov=at(1, 500))
    d.add_text(DocItemLabel.TEXT, "Rubber ducks do not quack.", prov=at(1, 450), parent=picture)
    [passage], _ = docling_passages(d, _chunk_tokenizer(None, 200))
    assert "Rubber ducks do not quack." in passage.text and passage.headings == ("Ducks",)


def test_a_heading_the_bookmarks_do_not_name_goes_under_the_last_they_do():
    d = DoclingDocument(name="b")
    d.add_page(1, Size(width=100, height=700))
    for n, (text, level) in enumerate((("Preface note", 1), ("Chapter Ten", 1), ("Figure 9.12.", 1), ("Example", 3),
                                       ("Supple Design", 1), ("Example", 3))):
        d.add_heading(text, level=level, prov=at(1, 650 - 20 * n))
    marks = [Mark(title="Chapter Ten", level=0, page_no=1), Mark(title="Supple Design", level=1, page_no=1)]
    BookHeadings(HeadingHierarchyOptions(enabled=True, use_numbering=False)).assign_heading_levels(d, outline=marks)
    assert [(t.text, t.level) for t in d.texts] == [
        ("Preface note", 1), ("Chapter Ten", 1), ("Figure 9.12.", 2), ("Example", 3), ("Supple Design", 2), ("Example", 4)]


def test_a_label_in_a_picture_is_kept_as_words_and_heads_nothing():
    d = DoclingDocument(name="b")
    d.add_page(1, Size(width=100, height=700))
    d.add_heading("Chapter Nine", prov=at(1, 650))
    picture = d.add_picture(prov=at(1, 600))
    d.add_heading("Figure 9.12.", prov=at(1, 600), parent=picture)
    d.add_heading("Chapter Ten", prov=at(1, 550))
    d.add_text(DocItemLabel.TEXT, "Supple design.", prov=at(1, 500))
    marks = [Mark(title="Chapter Nine", level=0, page_no=1), Mark(title="Chapter Ten", level=0, page_no=1)]
    BookHeadings(HeadingHierarchyOptions(enabled=True)).assign_heading_levels(d, outline=marks)
    passages, _ = docling_passages(d, _chunk_tokenizer(None, 200))
    assert [(p.headings, p.text) for p in passages] == [
        (("Chapter Nine",), "Figure 9.12."), (("Chapter Ten",), "Supple design.")]


def test_what_kind_of_picture_it_is_does_not_become_the_books_text():
    from docling_core.types.doc.document import (
        PictureClassificationMetaField,
        PictureClassificationPrediction,
        PictureMeta,
    )

    d = DoclingDocument(name="b")
    d.add_page(1, Size(width=100, height=700))
    d.add_heading("Structure", prov=at(1, 600))
    picture = d.add_picture(prov=at(1, 500))
    picture.meta = PictureMeta(classification=PictureClassificationMetaField(
        predictions=[PictureClassificationPrediction(class_name="flow_chart", confidence=0.9)]))
    assert "Flow chart" in d.export_to_markdown()  # Docling's default, which is the fault
    d.add_text(DocItemLabel.TEXT, "The client holds a strategy.", prov=at(1, 400))
    passages, _ = docling_passages(d, _chunk_tokenizer(None, 200))
    assert [p.text for p in passages] == ["The client holds a strategy."]
    markdown, _, _, pages = _markdown_with_pages(d)
    assert "low chart" not in markdown and not any("low chart" in text for _, text in pages)


LONG = "A family of algorithms, each in a class of its own, so that one can be put in the place of another. " * 3


def cut(*rows, limit=200):
    return [(p.headings, p.text, p.page) for p in join_short(
        [Passage(text, tuple(path.split(">")), n, "paragraph") for n, (path, text) in enumerate(rows, 1)],
        _chunk_tokenizer(None, limit))]


def test_a_short_section_joins_its_neighbor_and_keeps_its_heading():
    assert cut(("Strategy>Intent", LONG), ("Strategy>Also Known As", "Policy"), ("State>Intent", LONG)) == [
        (("Strategy",), f"Intent\n{LONG}\nAlso Known As\nPolicy", 1), (("State", "Intent"), LONG, 3)]


def test_a_line_that_opens_a_section_joins_its_first_part():
    assert cut(("Git>Tips", "A few things help."), ("Git>Tips>Foreach", LONG)) == [
        (("Git", "Tips"), f"A few things help.\nForeach\n{LONG}", 1)]


def test_a_short_passage_stands_alone_when_nothing_belongs_with_it_or_has_room():
    apart = [("Strategy>Also Known As", "Policy"), ("State>Intent", LONG)]
    assert len(cut(*apart)) == 2
    assert len(cut(("Preface", "Thanks."), ("Chapter 1", LONG))) == 2  # two chapters share no parent
    assert len(cut(("A>B", "Policy"), ("A>C", LONG), limit=40)) == 2


def test_a_run_of_short_sections_becomes_one_passage():
    [(headings, text, page)] = cut(("A>B", "One."), ("A>C", "Two."), ("A>D", "Three."))
    assert headings == ("A",) and page == 1 and text.split("\n") == ["B", "One.", "C", "Two.", "D", "Three."]


def test_pages_from_one_walk_match_a_walk_for_each_page():
    from sagerag.ingestion.docling import _pages, _parts

    d = DoclingDocument(name="b")
    for n in (1, 2, 3):
        d.add_page(n, Size(width=100, height=700))
    d.add_heading("Ducks", prov=at(1, 600))
    d.add_text(DocItemLabel.TEXT, "They fly.", prov=at(1, 500))
    picture = d.add_picture(prov=at(3, 500))
    d.add_text(DocItemLabel.TEXT, "Rubber ducks do not.", prov=at(3, 450), parent=picture)
    each = [(n, d.export_to_markdown(page_no=n, traverse_pictures=True)) for n in (1, 2, 3)]
    assert _pages(_parts(d, traverse_pictures=True)) == [(n, t) for n, t in each if t.strip()]
