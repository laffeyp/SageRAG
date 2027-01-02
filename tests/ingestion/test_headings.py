"""Titles Docling filed as page headers, and passages cut by its chunker (sprint 046).
Titles it missed, put in from the bookmarks (sprint 077).
Documents are made by hand; no model runs."""
import pytest

pytest.importorskip("docling")

from docling.datamodel.pipeline_options import HeadingHierarchyOptions  # noqa: E402
from docling.models.stages.heading_hierarchy.heading_hierarchy_model import _match_score  # noqa: E402
from docling.utils.pdf_outline import _PdfOutlineItem as Mark  # noqa: E402
from docling_core.types.doc import (  # noqa: E402
    BoundingBox,
    ContentLayer,
    CoordOrigin,
    DocItemLabel,
    DoclingDocument,
    GroupLabel,
    ProvenanceItem,
    SectionHeaderItem,
    Size,
    TextItem,
)
from docling_core.types.doc.document import TableCell, TableData  # noqa: E402

from sagerag.document import Passage  # noqa: E402
from sagerag.ingestion.docling import _markdown_with_pages  # noqa: E402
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


def pages(count):
    d = DoclingDocument(name="b")
    for n in range(1, count + 1):
        d.add_page(n, Size(width=100, height=700))
    return d


def place(page, top, height=20):
    """A box `top` points down the page, measured from the bottom as Docling's are."""
    box = BoundingBox(l=10, r=90, t=700 - top, b=700 - top - height, coord_origin=CoordOrigin.BOTTOMLEFT)
    return ProvenanceItem(page_no=page, bbox=box, charspan=(0, 1))


def words(d, text, page, top=300, **where):
    return d.add_text(DocItemLabel.TEXT, text, prov=place(page, top), **where)


def title_table(d, text, page, top, height=20):
    cell = TableCell(text=text, start_row_offset_idx=0, end_row_offset_idx=1, start_col_offset_idx=0,
                     end_col_offset_idx=1)
    d.add_table(TableData(num_rows=1, num_cols=1, table_cells=[cell]), prov=place(page, top, height))


def shape(d):
    """The body in reading order: a heading with one # for each level, other items by their words."""
    out = []
    for item, _ in d.iterate_items():
        if isinstance(item, SectionHeaderItem):
            out.append(f"{'#' * item.level} {item.text}")
        else:
            out.append(item.text if isinstance(item, TextItem) else f"<{item.label.value}>")
    return out


def headed(d, marks):
    """Run the whole heading step, and check that each bookmark has its heading."""
    BookHeadings(HeadingHierarchyOptions(enabled=True)).assign_heading_levels(d, outline=marks)
    headings = [t for t in d.texts if isinstance(t, SectionHeaderItem)]
    for mark in marks:
        assert any(h.prov[0].page_no == mark.page_no and _match_score(h.text, mark.title) >= 0.8
                   for h in headings), mark.title
    return shape(d)


def unchanged(d, marks):
    before = d.export_to_dict()
    headed(d, marks)
    return d.export_to_dict() == before


def test_a_title_read_as_a_table_is_put_in():
    d = pages(2)
    d.add_heading("Layers", prov=place(1, 50))
    words(d, LONG, 1)
    title_table(d, "18 BOUNDARY ANATOMY", 2, 50)
    words(d, "The architecture is defined by its boundaries. " * 4, 2)
    marks = [Mark(title="Layers", level=0, page_no=1), Mark(title="Boundary Anatomy", level=0, page_no=2)]
    assert headed(d, marks) == ["# Layers", LONG, "# Boundary Anatomy", "<table>", d.texts[-2].text]
    passages, _ = docling_passages(d, _chunk_tokenizer(None, 200))
    assert passages[0].headings == ("Layers",)
    assert {p.headings for p in passages[1:]} == {("Boundary Anatomy",)}


def test_a_title_that_is_nowhere_goes_before_the_next_item():
    d = pages(3)
    d.add_heading("Preface", prov=place(1, 50))
    words(d, "Thanks.", 1)
    words(d, "Algorithms.", 3)
    marks = [Mark(title="Preface", level=0, page_no=1), Mark(title="I Foundations", level=0, page_no=2)]
    assert headed(d, marks) == ["# Preface", "Thanks.", "# I Foundations", "Algorithms."]


def test_a_title_split_over_three_headings_is_put_in_and_its_pieces_become_text():
    d = pages(2)
    d.add_heading("Introduction", prov=place(1, 50))
    words(d, "What a pattern is.", 1)
    for top, piece in ((50, "Chapter 2"), (100, "A Case Study:"), (150, "Designing a Document Editor")):
        d.add_heading(piece, prov=place(2, top))
    words(d, "This chapter presents a case study.", 2)
    title = "Chapter 2: A Case Study: Designing a Document Editor"
    marks = [Mark(title="Introduction", level=0, page_no=1), Mark(title=title, level=0, page_no=2)]
    assert headed(d, marks) == [
        "# Introduction", "What a pattern is.", f"# {title}", "Chapter 2", "A Case Study:",
        "Designing a Document Editor", "This chapter presents a case study."]
    passages, _ = docling_passages(d, _chunk_tokenizer(None, 200))
    assert passages[-1].headings == (title,) and "Chapter 2" in passages[-1].text


def test_a_piece_that_another_bookmark_names_stays_a_heading():
    d = pages(1)
    d.add_heading("Case Study", prov=place(1, 100))
    d.add_heading("Document", prov=place(1, 300))
    d.add_heading("Editor", prov=place(1, 400))
    marks = [Mark(title="A Case Study of a Document Editor", level=0, page_no=1, y_top=50),
             Mark(title="Case Study", level=1, page_no=1, y_top=100)]
    assert headed(d, marks) == ["# A Case Study of a Document Editor", "## Case Study", "Document", "Editor"]


def test_two_bookmarks_on_one_page_keep_their_order_and_levels():
    d = pages(2)
    d.add_heading("Preface", prov=place(1, 50))
    words(d, "Algorithms.", 2)
    marks = [Mark(title="Preface", level=0, page_no=1), Mark(title="Foundations", level=0, page_no=2),
             Mark(title="The Role of Algorithms", level=1, page_no=2)]
    assert headed(d, marks) == ["# Preface", "# Foundations", "## The Role of Algorithms", "Algorithms."]


def test_text_above_where_a_bookmark_points_stays_above_it():
    d = pages(1)
    d.add_heading("Coupling", prov=place(1, 50))
    words(d, "The end of it.", 1, top=100)
    words(d, "Things that change together.", 1, top=400)
    marks = [Mark(title="Coupling", level=0, page_no=1), Mark(title="Cohesion", level=0, page_no=1, y_top=380)]
    assert headed(d, marks) == ["# Coupling", "The end of it.", "# Cohesion", "Things that change together."]


def test_a_bookmark_into_the_middle_of_a_title_goes_before_it():
    d = pages(1)
    words(d, "The end of chapter seventeen.", 1, top=30)
    title_table(d, "18 BOUNDARY ANATOMY", 1, 100, height=80)
    words(d, "Boundaries.", 1, top=300)
    assert headed(d, [Mark(title="Boundary Anatomy", level=0, page_no=1, y_top=125)]) == [
        "The end of chapter seventeen.", "# Boundary Anatomy", "<table>", "Boundaries."]


def test_a_section_with_no_place_goes_after_the_chapter_heading_already_there():
    d = pages(1)
    d.add_heading("Chapter Two", prov=place(1, 50))
    words(d, "Sorting.", 1)
    marks = [Mark(title="Chapter Two", level=0, page_no=1), Mark(title="Insertion sort", level=1, page_no=1)]
    assert headed(d, marks) == ["# Chapter Two", "## Insertion sort", "Sorting."]


def test_a_missing_chapter_goes_above_the_section_heading_already_there():
    d = pages(1)
    d.add_heading("Insertion sort", prov=place(1, 50))
    words(d, "Sorting.", 1)
    marks = [Mark(title="Getting Started", level=0, page_no=1, y_top=200),
             Mark(title="Insertion sort", level=1, page_no=1)]
    assert headed(d, marks) == ["# Getting Started", "## Insertion sort", "Sorting."]


def test_a_last_bookmark_with_nothing_after_it_goes_at_the_end():
    d = pages(2)
    d.add_heading("Summary", prov=place(1, 50))
    words(d, "That is all.", 1)
    marks = [Mark(title="Summary", level=0, page_no=1), Mark(title="Colophon", level=0, page_no=2)]
    assert headed(d, marks) == ["# Summary", "That is all.", "# Colophon"]


def test_a_title_goes_before_a_list_or_picture_that_opens_the_page_not_inside_it():
    for opening in (GroupLabel.LIST, DocItemLabel.PICTURE):
        d = pages(2)
        words(d, "Before.", 1)
        if opening == GroupLabel.LIST:
            holder = d.add_group(label=opening)
            d.add_list_item("First.", parent=holder, prov=place(2, 100))
        else:
            holder = d.add_picture(prov=place(2, 100))
            words(d, "Label.", 2, parent=holder)
        headed(d, [Mark(title="Bridge", level=0, page_no=2)])
        assert [ref.resolve(d) for ref in d.body.children][1:] == [d.texts[-1], holder]


def test_one_heading_shorter_than_its_bookmark_is_a_match():
    d = pages(1)
    d.add_heading("Singleton", prov=place(1, 50))
    words(d, "One of a kind.", 1)
    assert unchanged(d, [Mark(title="The Singleton Pattern", level=0, page_no=1)])


def test_a_document_whose_bookmarks_all_match_comes_out_as_it_was():
    d = pages(2)
    d.add_heading("Chapter 2", prov=place(1, 50))
    d.add_heading("Designing a Document Editor", prov=place(1, 100))
    d.add_heading("A Case Study: Designing a Document Editor", prov=place(1, 150))
    d.add_list_item("2.1 Design Problems", parent=d.add_group(label=GroupLabel.LIST), prov=place(2, 50))
    words(d, "Seven problems.", 2)
    BookHeadings(HeadingHierarchyOptions(enabled=True)).assign_heading_levels(
        d, outline=(marks := [Mark(title="A Case Study: Designing a Document Editor", level=0, page_no=1),
                              Mark(title="Design Problems", level=1, page_no=2)]))
    assert unchanged(d, marks)
    assert [t.text for t in d.texts if isinstance(t, SectionHeaderItem)][:2] == [
        "Chapter 2", "Designing a Document Editor"]
