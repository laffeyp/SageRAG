"""Pages stored and titles indexed (sprint 041), and reading a page back (sprint 042).
Deterministic: a stub embedder and an injected extractor; no backend."""
import json

import pytest

from sagerag import cli
from sagerag.cli import commands, repl
from sagerag.document import Engine, ExtractResult, Passage, Structure
from sagerag.exceptions import PageError
from sagerag.indexing.build import BuildSettings, BuildTools, build_pack
from sagerag.inference.captioning import StubCaptioner
from sagerag.inference.embedding import Embedder
from sagerag.ingestion.text import split_parts
from sagerag.packs.schema import connect
from sagerag.packs.store import book_title, documents, open_page
from sagerag.retrieval.search import SearchModels, SearchSettings, retrieve
from sagerag.signals import assert_signal, new_emitter


class Stub(Embedder):
    model = adapter = "stub"

    def __init__(self) -> None:
        self.seen: list[str] = []

    def __call__(self, texts):
        self.seen += texts
        return [[float(len(t) % 7), 1.0, float("lazy" in t.lower()), 0.0] for t in texts]


class Book:
    """Three pages: a contents table, a pattern, and its subheading; then an index."""
    engine = Engine.DOCLING
    TOC = "| Lazy Load . . . . . 2 |\n|---|\n| Unit of Work . . . . . 9 | Mapper . . . . . 12 |"
    PAGES = [(1, TOC), (2, "## Lazy Load\n\nAn object that knows how to get the rest."),
             (3, "## How It Works\n\nLeave a marker in its place."), (4, "## Index\n\nmarker, 3")]

    def extract(self, path):
        text, page_map = "", []
        for n, part in self.PAGES[1:]:
            page_map.append((len(text), n))
            text += part + "\n\n"
        return ExtractResult(text, 4, 1, 0, "docling", page_map=page_map, pages=self.PAGES,
                             tables=[Passage(self.TOC, page=1, kind="table")],
                             outline=[(0, "Patterns", 2), (1, "Lazy Load", 2), (0, "Index", 4)])


@pytest.fixture
def pack(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "Big_Book.pdf").write_bytes(b"x")
    d = tmp_path / "packs" / "p"
    em, stub = new_emitter(), Stub()
    assert build_pack("p", src, d / "pack.db", BuildSettings(), BuildTools(stub, Book()), em.emit) == 0
    return {"dir": d, "em": em, "stub": stub, "src": src}


def test_the_title_path_is_indexed_and_the_passage_is_left_as_it_was(pack, tmp_path):
    assert "Big Book > Patterns > Lazy Load > How It Works\nLeave a marker in its place." in pack["stub"].seen
    for word in ("patterns", "works"):  # found only in titles
        res = retrieve([pack["dir"]], word, SearchSettings(), SearchModels(Stub()), emit=new_emitter().emit,
                       trace_path=tmp_path / "t.json")
        trace = json.loads((tmp_path / "t.json").read_text())["packs"][0]
        assert trace["keyword"], word
    assert {r.text for r in res.packs[0].rows} == {"An object that knows how to get the rest.", "Leave a marker in its place."}
    assert "Big_Book.pdf p.3 > Patterns > Lazy Load > How It Works\n" in res.blocks[0]


def test_contents_and_index_are_stored_but_not_searched(pack):
    assert_signal(pack["em"], "SOURCE_CHUNKED", chunk_count=2, dropped_count=2)
    conn = connect(pack["dir"] / "pack.db")
    assert [r[0] for r in conn.execute("SELECT number FROM pages ORDER BY number")] == [1, 2, 3, 4]
    conn.close()


def test_the_reranker_reads_the_title(pack, tmp_path):
    seen = []

    def rerank(query, passages):
        seen.extend(passages)
        return [0.5] * len(passages)
    retrieve([pack["dir"]], "marker", SearchSettings(), SearchModels(Stub(), rerank), emit=new_emitter().emit,
             trace_path=tmp_path / "t.json")
    assert all(p.startswith("Big Book > Patterns > Lazy Load") for p in seen)


def test_asking_for_captions_rebuilds_the_pack(pack):
    em = new_emitter()
    tools = BuildTools(Stub(), Book(), captioner=StubCaptioner())
    build_pack("p", pack["src"], pack["dir"] / "pack.db", BuildSettings(), tools, em.emit)
    assert_signal(em, "SOURCE_CHUNKED", rel_path="Big_Book.pdf")
    assert json.loads((pack["dir"] / "pack.json").read_text())["captions"] is True


def test_a_text_without_pages_is_kept_in_parts_that_join_back():
    text = "\n\n".join(f"Paragraph {i}. " + "word " * 80 for i in range(40))
    parts = split_parts(text)
    assert "".join(t for _, _, t in parts) == text
    assert [n for n, _, _ in parts] == list(range(1, len(parts) + 1))
    assert all(1000 < len(t) < 5000 for _, _, t in parts)
    assert split_parts("") == []
    assert len(split_parts("x" * 20000)) > 5  # one unbroken paragraph


def test_book_title_drops_the_files_punctuation():
    assert book_title("on-the-art-of_writing.txt") == "on the art of writing"


# ---- reading a page back ----

def test_a_page_opens_whole_with_its_table(pack):
    page = open_page(pack["dir"], "Big_Book.pdf", 1)
    assert (page.unit, page.number, page.last) == ("page", 1, 4) and "Unit of Work" in page.text
    assert open_page(pack["dir"], "big book", 2).text.endswith("get the rest.")  # near enough a name


@pytest.mark.parametrize("document, number, reason, says", [
    ("Other.pdf", 1, "unknown_document", "Big_Book.pdf"), ("", 1, "unknown_document", "Big_Book.pdf"),
    ("Big_Book.pdf", 5, "unknown_page", "pages 1 to 4"), ("Big_Book.pdf", 0, "unknown_page", "pages 1 to 4")])
def test_a_page_that_is_not_there_says_what_is(pack, document, number, reason, says):
    with pytest.raises(PageError, match=says) as e:
        open_page(pack["dir"], document, number)
    assert e.value.reason == reason


def test_a_pack_from_before_pages_says_to_rebuild(pack):
    conn = connect(pack["dir"] / "pack.db")
    conn.execute("DROP TABLE pages")
    conn.commit(), conn.close()
    assert documents(pack["dir"])[0].last == 0
    with pytest.raises(PageError, match="sagerag build p"):
        open_page(pack["dir"], "Big_Book.pdf", 1)


@pytest.fixture
def workspace(pack, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "registry.json").write_text(json.dumps({"p": {"dir": str(pack["src"])}}))
    monkeypatch.setattr(commands, "load_search", lambda: (Stub(), None, None))
    monkeypatch.setattr(repl, "load_search", lambda: (Stub(), None, None))
    return tmp_path


def test_open_command(workspace, capsys):
    sink = workspace / "s.jsonl"
    assert cli.main(["open", "p", "Big_Book.pdf", "3", "--signals-out", str(sink)]) == 0
    assert capsys.readouterr().out == "## How It Works\n\nLeave a marker in its place.\n"
    row = json.loads(sink.read_text())
    assert (row["tag"], row["page"]) == ("PAGE_OPENED", 3) and "limit" not in row
    assert cli.main(["open", "p", "Big_Book.pdf", "9", "--signals-out", str(sink)]) == 1
    assert "pages 1 to 4" in capsys.readouterr().err
    assert json.loads(sink.read_text())["reason"] == "unknown_page"


def test_repl_opens_the_page_of_a_passage_and_turns_it(workspace, monkeypatch, capsys):
    typed = iter([":open 1", ":next", "marker", ":open 9", ":open 1", ":next", ":next", ":back", ":q"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(typed))
    sink = workspace / "s.jsonl"
    assert cli.main(["repl", "--signals-out", str(sink)]) == 0
    out = capsys.readouterr().out
    assert "ask a question first" in out and "open a page first" in out and ":open <n>, 1 to 2" in out
    pages = [r["page"] for r in map(json.loads, sink.read_text().splitlines()) if r["tag"] == "PAGE_OPENED"]
    first = pages[0]
    assert pages == ([2, 3, 4, 3] if first == 2 else [3, 4, 3]) and ("last page" in out) == (first == 3)


# ---- passages cut by Docling (sprints 046-047) ----

class DoclingBook(Book):
    def extract(self, path):
        return ExtractResult("", 4, 1, 0, "docling", pages=self.PAGES, left_out=2, passages=[
            Passage("An object that knows how to get the rest.", ("Patterns", "Lazy Load"), 2, "paragraph"),
            Passage("x = load()", ("Patterns", "Lazy Load", "How It Works"), 3, "code")])


def test_doclings_passages_are_indexed_as_it_cut_them(pack, tmp_path):
    d, em, stub = tmp_path / "packs" / "d", new_emitter(), Stub()
    build_pack("d", pack["src"], d / "pack.db", BuildSettings(), BuildTools(stub, DoclingBook()), em.emit)
    assert_signal(em, "SOURCE_CHUNKED", chunk_count=2, dropped_count=2)
    assert "Big Book > Patterns > Lazy Load > How It Works\nx = load()" in stub.seen
    conn = connect(d / "pack.db")
    assert conn.execute("SELECT kind, page, section FROM chunks ORDER BY id").fetchall() == [
        ("paragraph", 2, "Patterns > Lazy Load"), ("code", 3, "Patterns > Lazy Load > How It Works")]
    conn.close()
    assert open_page(d, "Big_Book.pdf", 1).unit == "page"


def test_changing_the_structure_rebuilds_the_pack(pack):
    assert json.loads((pack["dir"] / "pack.json").read_text())["structure"] == "docling"
    for structure, tag in (("docling", "SOURCE_UNCHANGED"), ("own", "SOURCE_CHUNKED")):
        em = new_emitter()
        settings, tools = BuildSettings(structure=Structure(structure)), BuildTools(Stub(), Book())
        build_pack("p", pack["src"], pack["dir"] / "pack.db", settings, tools, em.emit)
        assert_signal(em, tag, rel_path="Big_Book.pdf")


def test_add_records_the_structure_only_when_it_is_not_the_default(workspace):
    (workspace / "docs").mkdir()
    cli.main(["add", "docs", "--name", "a"]), cli.main(["add", "docs", "--name", "b", "--structure", "own"])
    reg = json.loads((workspace / "registry.json").read_text())
    assert "structure" not in reg["a"] and reg["b"]["structure"] == "own"
