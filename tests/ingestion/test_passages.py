"""Dividing a document into the passages and pages that a pack stores."""
from pathlib import Path

from sagerag.document import Engine, ExtractResult, Passage, PassageKind
from sagerag.ingestion.passages import Divided, divide
from sagerag.ingestion.text import TextExtractor

TARGET = 200
CONTENTS = "Lazy Load . . . . . 2 Unit of Work . . . . . 9 Mapper . . . . . 12"


def _divide(document: ExtractResult, captions: list[Passage] | None = None) -> Divided:
    return divide(document, captions or [], target_tokens=TARGET, tokenizer=None)


def _paged(
    pages: list[tuple[int, str]],
    outline: list[tuple[int, str, int]],
    tables: list[Passage] | None = None,
    left_out: int = 0,
) -> ExtractResult:
    """A document whose Markdown is its pages one after another, without Docling's passages."""
    markdown, page_map = "", []
    for number, text in pages:
        page_map.append((len(markdown), number))
        markdown += text + "\n\n"
    return ExtractResult(
        markdown, 1, len(tables or []), 0, Engine.DOCLING,
        page_map=page_map, pages=pages, outline=outline, tables=tables or [], left_out=left_out,
    )


def _text_file(text: str) -> ExtractResult:
    return ExtractResult(text, 1, 0, 0, Engine.TEXT)


def _caption(page: int | None) -> Passage:
    return Passage("A diagram of the loader.", page=page, kind=PassageKind.FIGURE_CAPTION)


def test_doclings_passages_are_kept_and_a_caption_takes_the_last_heading_at_or_before_its_page() -> None:
    cut = [
        Passage("An object that loads late.", ("Patterns", "Lazy Load"), 1),
        Passage("A list of changes.", ("Patterns", "Unit of Work"), 3),
    ]
    pages = [(1, "one"), (2, "two"), (3, "three")]
    document = ExtractResult("", 1, 0, 0, Engine.DOCLING, pages=pages, passages=cut, left_out=2)

    divided = _divide(document, [_caption(2), _caption(3)])

    assert divided.passages[:2] == cut
    assert [(c.page, c.headings) for c in divided.passages[2:]] == [
        (2, ("Patterns", "Lazy Load")),
        (3, ("Patterns", "Unit of Work")),
    ]
    assert divided.pages == pages
    assert divided.left_out == 2


def test_a_paged_document_takes_headings_from_the_title_path_and_pages_from_the_page_map() -> None:
    pages = [(2, "## Lazy Load\n\nAn object that loads late."), (3, "## How It Works\n\nLeave a marker.")]
    document = _paged(pages, [(0, "Patterns", 2), (1, "Lazy Load", 2)])

    divided = _divide(document)

    assert [(p.text, p.headings, p.page, p.part) for p in divided.passages] == [
        ("An object that loads late.", ("Patterns", "Lazy Load"), 2, None),
        ("Leave a marker.", ("Patterns", "Lazy Load", "How It Works"), 3, None),
    ]
    assert divided.pages == pages


def test_contents_pages_and_the_back_index_are_left_out_and_counted() -> None:
    pages = [
        (1, f"## Contents\n\n{CONTENTS}"),
        (2, "## Lazy Load\n\nAn object that loads late."),
        (4, "## Index\n\nmarker, 3"),
    ]
    tables = [Passage(CONTENTS, page=1, kind=PassageKind.TABLE)]
    document = _paged(pages, [(0, "Lazy Load", 2), (0, "Index", 4)], tables, left_out=1)

    divided = _divide(document)

    assert [p.text for p in divided.passages] == ["An object that loads late."]
    assert divided.left_out == 4  # two chunks, one table, and the one the document had left out
    assert divided.pages == pages


def test_a_long_text_file_is_given_numbered_parts() -> None:
    text = "\n\n".join(f"Paragraph {i}. " + "word " * 80 for i in range(40))

    divided = _divide(_text_file(text))

    assert [number for number, _ in divided.pages] == list(range(1, len(divided.pages) + 1))
    assert len(divided.pages) > 1
    assert "".join(part for _, part in divided.pages) == text
    for passage in divided.passages:
        assert passage.page is None
        assert passage.part is not None
        assert passage.text[:20] in divided.pages[passage.part - 1][1]


def test_a_short_text_file_is_given_no_part_and_keeps_its_own_headings() -> None:
    text = "# Loading\n\nAn object that loads late.\n"

    divided = _divide(_text_file(text))

    assert [(p.headings, p.page, p.part) for p in divided.passages] == [(("Loading",), None, None)]
    assert divided.pages == [(1, text)]


def test_a_comment_in_a_source_file_stays_in_its_passage_and_makes_no_section(tmp_path: Path) -> None:
    source = tmp_path / "load.py"
    source.write_text("# open the file first\nhandle = open(path)\n\n# then read it\ndata = handle.read()\n")

    divided = _divide(TextExtractor().extract(source))

    assert [(p.text, p.headings) for p in divided.passages] == [(source.read_text().rstrip(), ())]


def test_a_markdown_file_keeps_its_headings(tmp_path: Path) -> None:
    notes = tmp_path / "NOTES.MD"
    notes.write_text("# Loading\n\nAn object that loads late.\n")

    divided = _divide(TextExtractor().extract(notes))

    assert [(p.text, p.headings) for p in divided.passages] == [("An object that loads late.", ("Loading",))]


def test_chunks_come_before_captions_and_tables_come_last() -> None:
    pages = [(2, "## Lazy Load\n\nAn object that loads late.")]
    tables = [Passage("| a | b |", page=2, kind=PassageKind.TABLE)]
    document = _paged(pages, [(0, "Patterns", 2), (1, "Lazy Load", 2)], tables)

    divided = _divide(document, [_caption(2)])

    assert [p.kind for p in divided.passages] == [
        PassageKind.PARAGRAPH,
        PassageKind.FIGURE_CAPTION,
        PassageKind.TABLE,
    ]
    assert divided.passages[-1].headings == ("Patterns", "Lazy Load")
