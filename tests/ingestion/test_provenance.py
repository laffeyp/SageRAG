"""Page provenance (sprint 013): a chunk's page flows from the extractor's offset->page map
into `chunks.page`, through `retrieve`, into the citation `[n] <rel_path> p.<n> > <section>`.

Deterministic tests use a stub extractor with a hand-built page_map and a stub embedder
(no network, no Docling). The `through_real` test builds the Kleppmann PDF through Docling
with a stub captioner and checks pages against the book.
"""
import shutil
from pathlib import Path

import pytest

from sagerag.document import ExtractResult, Figure, page_at
from sagerag.indexing.build import build_pack
from sagerag.inference.captioning import StubCaptioner
from sagerag.inference.embedding import Embedder
from sagerag.ingestion.text import TextExtractor
from sagerag.packs.schema import connect
from sagerag.packs.store import FoundPassage
from sagerag.retrieval.presentation import fill_template, load_template
from sagerag.retrieval.search import SearchModels, SearchSettings, retrieve
from sagerag.signals import assert_signal, new_emitter

ROOT = Path(__file__).resolve().parents[2]
PDFS = sorted((ROOT / "corpora" / "books").glob("Martin-Kleppmann*.pdf"))

MARKERS = {"alpha": [1, 0, 0, 0], "beta": [0, 1, 0, 0], "figure": [0, 0, 1, 0]}


class StubEmbedder(Embedder):
    model = "stub"
    adapter = "stub"

    def __call__(self, texts):
        out = []
        for t in texts:
            low = t.lower()
            out.append([float(x) for x in next((v for k, v in MARKERS.items() if k in low), [0, 0, 0, 1])])
        return out


def _paged_text():
    """Two sections; section Two's body starts at offset >= 120 (its heading is at exactly 120)."""
    head = "# One\n\nalpha opens here.\n\n"
    pad = "x" * (120 - len(head) - 2)
    first = head + pad + "\n\n"  # 'pad' is a paragraph so the heading lands on offset 120
    assert len(first) == 120
    return first + "# Two\n\nbeta continues here.\n"


class PagedStubExtractor:
    engine = "docling"

    def __init__(self, page_map):
        self.page_map = page_map

    def extract(self, path):
        text = _paged_text()
        fig = Figure(b"\x89PNG-stub", 7, '{"l":0,"t":0,"r":1,"b":1,"origin":"BOTTOMLEFT"}', "Figure 1. alpha figure.")
        return ExtractResult(text, 4, 0, 1, "docling", [fig], [], self.page_map)


def _build(tmp, extractor, files=None):
    src = tmp / "src"
    src.mkdir(exist_ok=True)
    for name, body in (files or {"doc.pdf": "stub"}).items():
        (src / name).write_text(body, encoding="utf-8")
    pack_dir = tmp / "packs" / "p"
    em = new_emitter()
    code = build_pack(
        pack_name="p", source_dir=src, pack_path=pack_dir / "pack.db",
        emit=em.emit, embedder=StubEmbedder(), extractor=extractor, captioner=StubCaptioner(),
    )
    assert code == 0
    return pack_dir


def _rows(pack_dir):
    conn = connect(pack_dir / "pack.db")
    try:
        return conn.execute("SELECT text, char_start, section, kind, page FROM chunks ORDER BY id").fetchall()
    finally:
        conn.close()


def test_page_at_rule():
    pm = [(0, 4), (120, 5)]
    assert [page_at(pm, o) for o in (0, 119, 120, 5000)] == [4, 4, 5, 5]
    assert page_at([(10, 3)], 9) is None
    assert page_at(None, 0) is None and page_at([], 0) is None


def test_pages_in_chunk_rows_and_retrieval(tmp_path):
    pack_dir = _build(tmp_path, PagedStubExtractor([(0, 4), (120, 5)]))
    rows = _rows(pack_dir)
    by_text = {r[0]: r for r in rows}
    one = next(r for r in rows if r[2] == "One")
    two = next(r for r in rows if r[2] == "Two")
    assert one[1] < 120 and one[4] == 4
    assert two[1] >= 120 and two[4] == 5
    fig = next(r for r in rows if r[3] == "figure_caption")
    assert fig[4] == 7  # the _FigureRec page, not the page map
    assert len(by_text) == len(rows) == 3

    em = new_emitter()
    res = retrieve([pack_dir], "alpha beta figure", SearchSettings(top=10), SearchModels(StubEmbedder()),
                   emit=em.emit, trace_path=tmp_path / "t.json")
    got = {"fig" if r.kind == "figure_caption" else r.section: r.page for r in res.packs[0].rows}
    assert got == {"One": 4, "Two": 5, "fig": 7}
    block = res.blocks[0]
    assert "[1] doc.pdf p." in block
    assert "doc.pdf p.4 > One\n" in block and "doc.pdf p.5 > Two\n" in block
    assert "doc.pdf p.7 > Two\n" in block  # a figure takes the section its page falls in
    assert_signal(em, "RETRIEVE_COMPLETE", block_count=1)


def test_text_source_has_null_page_and_block_omits_p(tmp_path):
    pack_dir = _build(tmp_path, TextExtractor(), {"n.md": "# Alpha\n\nalpha notes.\n"})
    rows = _rows(pack_dir)
    assert rows and all(r[4] is None for r in rows)
    res = retrieve([pack_dir], "alpha", SearchSettings(), SearchModels(StubEmbedder()), emit=new_emitter().emit,
                   trace_path=tmp_path / "t.json")
    assert res.packs[0].rows[0].page is None
    assert "[1] n.md > Alpha\n" in res.blocks[0]
    assert " p." not in res.blocks[0].split("\n")[2]


def test_block_citation_forms():
    def cite(**kw):
        return fill_template([FoundPassage("T", "f.pdf", **kw)], load_template()).split("\n")[2]
    assert cite(page=4, section="S") == "[1] f.pdf p.4 > S"
    assert cite(page=None, section="S") == "[1] f.pdf > S"
    assert cite(page=4, section=None) == "[1] f.pdf p.4"
    assert cite(page=None, section=None) == "[1] f.pdf"


# ---- real book (minutes; Docling extract dominates) ----

@pytest.mark.through_real
def test_kleppmann_pages_through_real_docling(tmp_path):
    pytest.importorskip("docling")
    if not PDFS:
        pytest.skip("Kleppmann PDF not in corpora/books")
    from sagerag.ingestion.docling import DoclingExtractor

    src = tmp_path / "src"
    src.mkdir()
    shutil.copy(PDFS[0], src / "ddia.pdf")
    pack_dir = tmp_path / "packs" / "ddia"
    em = new_emitter()
    code = build_pack(
        pack_name="ddia", source_dir=src, pack_path=pack_dir / "pack.db",
        emit=em.emit, embedder=StubEmbedder(), extractor=DoclingExtractor(),
        captioner=StubCaptioner(),
    )
    assert code == 0
    done = assert_signal(em, "BUILD_COMPLETE", exit_code=0).payload
    print("elapsed_seconds", done["elapsed_seconds"])
    n_pages = _pdf_pages(PDFS[0])
    conn = connect(pack_dir / "pack.db")
    try:
        text_rows = conn.execute("SELECT page, section FROM chunks WHERE kind='paragraph'").fetchall()
        total = conn.execute("SELECT count(*) FROM chunks").fetchone()[0]
        print("chunks", total, "paragraph", len(text_rows), "pages", n_pages)
        assert all(p is not None and 1 <= p <= n_pages for p, _ in text_rows)
        sections = {s for _, s in text_rows if s}
        assert len(sections) > 100 and sum(1 for _, s in text_rows if s) > 0.9 * len(text_rows)
        # prior build: 539 chunks from export_to_markdown (WORKING_AGREEMENT.md); same ballpark
        assert 400 <= len(text_rows) <= 800
        # Ground truth: the PDF's own page text (pypdfium2), independent of Docling.
        pdf_pages = _pdf_page_texts(PDFS[0])
        ok = bad = 0
        for text, page in conn.execute("SELECT text, page FROM chunks WHERE kind='paragraph'"):
            key = _norm(text)[:50]
            where = [i + 1 for i, t in enumerate(pdf_pages) if key in t]
            if not where:
                continue  # text not locatable in the PDF text layer (tables, OCR)
            ok, bad = (ok + 1, bad) if page in where else (ok, bad + 1)
        print("pdf-verified chunk pages: ok", ok, "wrong", bad)
        # Page provenance is the char_start rule (sprint 013) and is unchanged.
        # This cross-checks each chunk's page against pypdfium2's text layer -- a
        # second PDF extractor that splits pages independently of Docling -- so at
        # a chunk boundary the two can disagree on which page a line sits on. At
        # the 700-token profile (sprint 026) 1 of 567 chunks disagrees; allow a
        # handful of such boundary disagreements, not a blanket pass: a real
        # mis-citation (many wrong) still fails here.
        assert bad <= 2 and ok > 0.9 * len(text_rows)
    finally:
        conn.close()

    # retrieve a known term: the returned chunk's page matches the book and the block cites it
    em2 = new_emitter()
    res = retrieve([pack_dir], "Paxos", SearchSettings(top=8), SearchModels(StubEmbedder()),
                   emit=em2.emit, trace_path=tmp_path / "t.json")
    hits = [r for r in res.packs[0].rows if "Paxos" in r.text]
    assert hits
    for r in hits:
        where = [i + 1 for i, t in enumerate(pdf_pages) if _norm(r.text)[:50] in t]
        assert r.page in where, (r.page, where)
        assert f"ddia.pdf p.{r.page}" in res.blocks[0]


def _norm(s):
    import re
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _pdf_page_texts(path):
    import pypdfium2
    pdf = pypdfium2.PdfDocument(str(path))
    return [_norm(pdf[i].get_textpage().get_text_range()) for i in range(len(pdf))]


def _pdf_pages(path) -> int:
    import pypdfium2
    return len(pypdfium2.PdfDocument(str(path)))
