"""`sagerag check` (sprint 048). PDFs are made with pypdfium2; no model runs."""
import pypdfium2 as pdfium
import pytest

from sagerag import cli
from sagerag.ingestion import checking
from sagerag.ingestion.checking import check, check_file, ranges


@pytest.fixture
def book(tmp_path, monkeypatch):
    """A PDF of 60 blank pages, given text and bookmarks by the test."""
    doc = pdfium.PdfDocument.new()
    for _ in range(60):
        doc.new_page(200, 300)
    path = tmp_path / "Book.pdf"
    doc.save(str(path))

    def with_(outline, ocr=False):
        monkeypatch.setattr(checking, "pdf_outline", lambda p: outline)
        monkeypatch.setattr(checking, "_pdf_needs_ocr", lambda p: ocr)
        return check_file(path)
    return with_


def test_no_bookmarks_and_scanned_are_said(book):
    r = book([], ocr=True)
    assert (r.pages, r.bookmarks, r.depth) == (60, 0, 0)
    assert "OCR" in r.notes[0] and "no bookmarks" in r.notes[1]


def test_few_bookmarks_lost_titles_and_pages_left_out(book):
    r = book([(0, "Contents", 2), (0, "Index", 55)])
    assert r.left_out == tuple(range(55, 61))
    assert "few bookmarks" in r.notes[0]
    assert "Contents (p.2); Index (p.55)" in r.notes[1]  # the pages are blank


def test_a_chapter_number_only_in_the_bookmark_is_no_loss():
    assert checking._on("Chapter 4: Comments", "4comments") and checking._on("PART I Introduction", "introduction")
    assert checking._on("5.2 Circuit Breaker", "circuitbreaker") and not checking._on("Proxy", "intent")


def test_a_file_that_cannot_be_read_is_said(tmp_path):
    (tmp_path / "bad.pdf").write_bytes(b"no")
    (tmp_path / "a.zip").write_bytes(b"x")
    (tmp_path / "b.txt").write_text("fine")
    (tmp_path / ".DS_Store").write_bytes(b"x")
    zip_, txt, bad = check(tmp_path)
    assert "will be skipped" in zip_.notes[0] and "cannot be opened" in bad.notes[0] and txt.notes == []


def test_ranges():
    assert ranges({8, 5, 6, 7, 12}) == "5-8, 12" and ranges([]) == ""


def test_command_prints_a_line_a_file_in_a_pipe(tmp_path, capsys):
    (tmp_path / "b.txt").write_text("x")
    assert cli.main(["check", str(tmp_path)]) == 0
    assert capsys.readouterr().out == "b.txt\t0 pages\t0 bookmarks\t0 levels\tindex left out none\n"
    assert cli.main(["check", str(tmp_path / "nope")]) == 1
