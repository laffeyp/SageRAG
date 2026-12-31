"""Reading documents. Unit tests never import docling; the
integration test ingests the real Kleppmann PDF and skips if docling or
Ollama is absent."""
import json
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

import pytest

from sagerag.document import ExtractResult
from sagerag.exceptions import NoExtractorError
from sagerag.indexing.build import build_pack
from sagerag.inference.captioning import StubCaptioner
from sagerag.ingestion.docling import DoclingExtractor
from sagerag.ingestion.reader import default_extractor
from sagerag.ingestion.text import TextExtractor
from sagerag.packs.schema import connect
from sagerag.signals import assert_no_signal, assert_signal, new_emitter

ROOT = Path(__file__).resolve().parents[2]
PDFS = sorted((ROOT / "corpora" / "books").glob("Martin-Kleppmann*.pdf"))
MODEL = "embeddinggemma-2:latest"


def test_the_command_line_starts_without_the_heavy_libraries():
    heavy = "{'docling', 'torch', 'sentence_transformers', 'transformers'}"
    done = subprocess.run([sys.executable, "-c", f"import sys, sagerag.cli; print({heavy} & set(sys.modules))"],
                          capture_output=True, text=True, cwd=ROOT)
    assert done.stdout.strip() == "set()", done.stderr


def test_text_extractor_returns_text(tmp_path):
    f = tmp_path / "a.md"
    f.write_text("# Title\n\nbody one\n\nbody two\n", encoding="utf-8")
    r = TextExtractor().extract(f)
    assert isinstance(r, ExtractResult)
    assert r.markdown == "# Title\n\nbody one\n\nbody two\n"
    assert r.engine == "text" == TextExtractor.engine
    assert r.element_count == 3 and r.table_count == 0 and r.figure_count == 0


def test_text_extractor_empty_file_counts_one(tmp_path):
    f = tmp_path / "e.txt"
    f.write_text("", encoding="utf-8")
    assert TextExtractor().extract(f).element_count == 1


def test_text_extractor_rejects_non_utf8(tmp_path):
    f = tmp_path / "bad.txt"
    f.write_bytes(b"\xff\xfe\x00bad")
    with pytest.raises(UnicodeDecodeError):
        TextExtractor().extract(f)


def test_default_extractor_routing(tmp_path):
    docling = DoclingExtractor()
    md = tmp_path / "x.md"
    md.write_text("hello\n", encoding="utf-8")
    chosen = default_extractor(md, docling)
    assert chosen.extract(md).engine == "text"
    assert chosen.engine == "text"
    for name in ("book.pdf", "a.epub", "a.docx", "a.html", "a.htm", "A.PDF"):
        assert default_extractor(Path(name), docling) is docling
    for name in ("a.txt", "a.py", "a.sql", "a.go"):
        assert isinstance(default_extractor(Path(name), docling), TextExtractor)
    xyz = tmp_path / "f.xyz"
    xyz.write_bytes(b"\x00\x01")
    with pytest.raises(NoExtractorError):
        default_extractor(xyz, docling)


def _ollama_up():
    try:
        with urllib.request.urlopen("http://localhost:11434/api/tags", timeout=3) as r:
            return MODEL in [m["name"] for m in json.loads(r.read())["models"]]
    except Exception:
        return False


def test_kleppmann_pdf_ingests_through_docling(tmp_path):
    pytest.importorskip("docling")
    if not PDFS:
        pytest.skip("Kleppmann PDF not in corpora/books")
    if not _ollama_up():
        pytest.skip(f"Ollama unreachable or {MODEL} not installed")
    from sagerag.inference.embedding import OllamaEmbedder

    src = tmp_path / "src"
    src.mkdir()
    shutil.copy(PDFS[0], src / "ddia.pdf")
    pack_path = tmp_path / "packs" / "ddia" / "pack.db"
    em = new_emitter()
    code = build_pack(
        pack_name="ddia", source_dir=src, pack_path=pack_path,
        emit=em.emit, embedder=OllamaEmbedder(MODEL), extractor=DoclingExtractor(),
        captioner=StubCaptioner(),  # real VLM captioning is test_captioning.py's job
    )
    for s in em.snapshot():
        print(s.tag, {k: v for k, v in s.payload.items() if k != "content_hash"})
    assert code == 0
    ext = assert_signal(em, "SOURCE_EXTRACTED", rel_path="ddia.pdf", engine="docling").payload
    assert 100 <= ext["element_count"] < 100000
    assert ext["table_count"] >= 1
    chunked = assert_signal(em, "SOURCE_CHUNKED", rel_path="ddia.pdf").payload
    assert chunked["chunk_count"] > 100
    assert_no_signal(em, "SOURCE_SKIPPED")
    assert_signal(em, "BUILD_COMPLETE", exit_code=0)

    conn = connect(pack_path)
    try:
        n_chunks = conn.execute("SELECT count(*) FROM chunks").fetchone()[0]
        n_vec = conn.execute("SELECT count(*) FROM vec_chunks").fetchone()[0]
        assert n_chunks == chunked["chunk_count"] and n_vec == n_chunks
        hits = conn.execute(
            "SELECT c.title || ' ' || c.text FROM fts_chunks f JOIN chunks c ON c.id = f.rowid "
            "WHERE fts_chunks MATCH 'replication'"
        ).fetchall()
        assert len(hits) > 0 and all("replication" in t.lower() for (t,) in hits)
    finally:
        conn.close()


def test_outline_is_empty_when_there_is_none_to_read(tmp_path):
    from sagerag.ingestion.pdf import pdf_outline
    (tmp_path / "broken.pdf").write_bytes(b"not a pdf")
    (tmp_path / "a.txt").write_text("x")
    assert pdf_outline(tmp_path / "broken.pdf") == pdf_outline(tmp_path / "a.txt") == []


def test_outline_of_a_real_book():
    from sagerag.ingestion.pdf import pdf_outline
    book = ROOT / "corpora" / "sw-arch" / "Patterns of Enterprise Application Architecture.pdf"
    if not book.is_file():
        pytest.skip("Patterns of Enterprise Application Architecture is not in corpora/sw-arch")
    outline = pdf_outline(book)
    assert len(outline) == 122
    assert [p for _, t, p in outline if t == "Lazy Load"] == [200]
