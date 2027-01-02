"""test_incremental_build.py (sprint 018): a build syncs a pack to its documents.

Deterministic, offline: a StubEmbedder and the default text path (serial via
workers=1). Drives the four operations against one pack directory and asserts on
the signal trace and the rows — add, change, and remove are the three cases of
one operation, and an unchanged document is never re-embedded.
"""
import json
from pathlib import Path

import pytest

from sagerag.document import Engine, ExtractResult, Passage
from sagerag.indexing.build import BuildSettings, BuildTools, build_pack
from sagerag.inference.embedding import Embedder
from sagerag.ingestion.text import TextExtractor
from sagerag.packs.schema import connect
from sagerag.signals import assert_no_signal, assert_signal, new_emitter


class StubEmbedder(Embedder):
    model = "stub"
    adapter = "stub"

    def __call__(self, texts):
        # deterministic dim-3 vector per text; same text -> same vector
        return [[float(len(t) % 7), float(sum(map(ord, t)) % 11), 1.0] for t in texts]


def _write(src: Path, files: dict) -> None:
    src.mkdir(parents=True, exist_ok=True)
    for name, body in files.items():
        (src / name).write_text(body, encoding="utf-8")


def _build(src: Path, pack_db: Path, leave_out=()):
    em = new_emitter()
    settings = BuildSettings(workers=1, leave_out=frozenset(leave_out))
    code = build_pack("p", src, pack_db, settings, BuildTools(StubEmbedder()), em.emit)
    return em, code


def _rows_by_rel(pack_db: Path) -> dict:
    """{rel_path: [(chunk_id, text, embedding_bytes), ...]} ordered by chunk id."""
    conn = connect(pack_db)
    try:
        rows = conn.execute(
            "SELECT s.rel_path, c.id, c.text, v.embedding "
            "FROM chunks c JOIN sources s ON c.source_id = s.id "
            "JOIN vec_chunks v ON v.rowid = c.id ORDER BY s.rel_path, c.id"
        ).fetchall()
    finally:
        conn.close()
    out: dict = {}
    for rel, cid, text, emb in rows:
        out.setdefault(rel, []).append((cid, text, bytes(emb)))
    return out


def _embed_batches(em):
    return [s for s in em.snapshot() if s.tag == "EMBED_BATCH_REQUESTED"]


def test_build_syncs_pack_to_its_documents(tmp_path):
    src = tmp_path / "src"
    pack_db = tmp_path / "packs" / "p" / "pack.db"
    _write(src, {
        "a.md": "# Alpha\n\nalpha notes on storage engines.\n",
        "b.md": "# Beta\n\nbeta notes on indexing and layout.\n",
    })

    # 1. first build: both files new.
    em, code = _build(src, pack_db)
    assert code == 0
    assert_signal(em, "BUILD_COMPLETE", sources_built=2, sources_unchanged=0, sources_removed=0)
    r1 = _rows_by_rel(pack_db)
    assert set(r1) == {"a.md", "b.md"}
    a_rows = r1["a.md"]

    # 2. no change: both skipped, nothing read or embedded.
    em, code = _build(src, pack_db)
    assert code == 0
    tags = [s.tag for s in em.snapshot()]
    assert tags.count("SOURCE_UNCHANGED") == 2
    assert "SOURCE_READ" not in tags
    assert _embed_batches(em) == []
    assert_signal(em, "BUILD_COMPLETE", sources_built=0, sources_unchanged=2, sources_removed=0)
    assert _rows_by_rel(pack_db)["a.md"] == a_rows  # identical ids, text, vectors

    # 3. change b: only b re-read and re-embedded; a untouched.
    (src / "b.md").write_text("# Beta\n\nbeta REWRITTEN: transactions and locking.\n", encoding="utf-8")
    em, code = _build(src, pack_db)
    assert code == 0
    assert_signal(em, "SOURCE_UNCHANGED", rel_path="a.md")
    assert_signal(em, "SOURCE_READ", rel_path="b.md")
    assert_signal(em, "SOURCE_CHUNKED", rel_path="b.md")
    assert all(s.payload.get("rel_path") != "a.md"
               for s in em.snapshot() if s.tag == "SOURCE_READ")
    assert len(_embed_batches(em)) >= 1  # b's chunk(s) embedded
    r3 = _rows_by_rel(pack_db)
    assert r3["a.md"] == a_rows  # a's ids and vectors unchanged
    assert r3["b.md"] != r1["b.md"]  # b's rows replaced

    # 4. add c: only c embedded; a and b unchanged.
    (src / "c.md").write_text("# Gamma\n\ngamma notes on replication.\n", encoding="utf-8")
    em, code = _build(src, pack_db)
    assert code == 0
    assert_signal(em, "SOURCE_READ", rel_path="c.md")
    assert_signal(em, "BUILD_COMPLETE", sources_built=1, sources_unchanged=2, sources_removed=0)
    r4 = _rows_by_rel(pack_db)
    assert set(r4) == {"a.md", "b.md", "c.md"}
    assert r4["a.md"] == a_rows

    # 5. b's file goes missing: the pack keeps what it holds of it.
    (src / "b.md").unlink()
    em, code = _build(src, pack_db)
    assert code == 0 and _rows_by_rel(pack_db) == r4
    assert_no_signal(em, "SOURCE_REMOVED")

    # 6. leave b out: its rows dropped, SOURCE_REMOVED emitted, nothing embedded.
    em, code = _build(src, pack_db, leave_out=("b.md",))
    assert code == 0
    assert_signal(em, "SOURCE_REMOVED", rel_path="b.md")
    assert_signal(em, "BUILD_COMPLETE", sources_built=0, sources_unchanged=2, sources_removed=1)
    assert _embed_batches(em) == []
    r5 = _rows_by_rel(pack_db)
    assert set(r5) == {"a.md", "c.md"}  # b gone, a and c intact
    assert r5["a.md"] == a_rows
    # b's vec rows are gone too: vec row count equals chunk count.
    conn = connect(pack_db)
    try:
        n_chunks = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        n_vecs = conn.execute("SELECT COUNT(*) FROM vec_chunks").fetchone()[0]
    finally:
        conn.close()
    assert n_chunks == n_vecs


class ByDoclingOrText:
    """A PDF comes back already cut, as Docling gives it; any other file is read as text."""

    engine = Engine.TEXT

    def extract(self, path: Path) -> ExtractResult:
        if path.suffix == ".pdf":
            return ExtractResult("", 1, 0, 0, Engine.DOCLING, pages=[(1, "a page")], passages=[Passage("a page", page=1)])
        return TextExtractor().extract(path)


def test_text_files_of_a_pack_cut_with_overlap_are_read_again_once(tmp_path):
    src = tmp_path / "src"
    pack_db = tmp_path / "packs" / "p" / "pack.db"
    pack_json = pack_db.parent / "pack.json"
    _write(src, {"a.md": "# Alpha\n\nalpha notes.\n", "b.py": "# a comment\nx = 1\n", "book.pdf": "a page"})
    tools = BuildTools(StubEmbedder(), extractor=ByDoclingOrText())

    def build():
        em = new_emitter()
        assert build_pack("p", src, pack_db, BuildSettings(workers=1), tools, em.emit) == 0
        return em

    def read(em):
        return [s.payload["rel_path"] for s in em.snapshot() if s.tag == "SOURCE_READ"]

    build()
    before = _rows_by_rel(pack_db)
    info = json.loads(pack_json.read_text())
    assert "overlap" not in info["chunking"]
    info["chunking"]["overlap"] = 0.15  # as an earlier version wrote it
    pack_json.write_text(json.dumps(info))

    em = build()

    assert read(em) == ["a.md", "b.py"]
    assert_signal(em, "SOURCE_UNCHANGED", rel_path="book.pdf")
    assert_signal(em, "BUILD_COMPLETE", sources_built=2, sources_unchanged=1, sources_removed=0)
    after = _rows_by_rel(pack_db)
    assert after["book.pdf"] == before["book.pdf"]
    assert [text for _, text, _ in after["b.py"]] == ["# a comment\nx = 1"]
    assert "overlap" not in json.loads(pack_json.read_text())["chunking"]

    em = build()

    assert read(em) == [] and _embed_batches(em) == []
    assert_signal(em, "BUILD_COMPLETE", sources_built=0, sources_unchanged=3)


def test_fresh_build_writes_meta_marker(tmp_path):
    src = tmp_path / "src"
    pack_db = tmp_path / "packs" / "p" / "pack.db"
    _write(src, {"a.md": "# Alpha\n\nalpha notes.\n"})
    _build(src, pack_db)
    conn = connect(pack_db)
    try:
        meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
    finally:
        conn.close()
    assert meta["schema_version"] == "4"
    assert meta["embedding_model"] == "stub"
    assert meta["vocab_version"] == "0.7"


@pytest.mark.through_real
def test_incremental_with_real_qwen3_embedder(tmp_path):
    """Real backend: a no-change rebuild embeds zero and adding one document
    embeds only that document, through the real Qwen3 embedder."""
    from sagerag.inference.embedding import SentenceTransformerEmbedder

    emb = SentenceTransformerEmbedder()
    src = tmp_path / "src"
    pack_db = tmp_path / "packs" / "r" / "pack.db"
    _write(src, {
        "a.md": "# Alpha\n\nalpha on storage engines.\n",
        "b.md": "# Beta\n\nbeta on indexing and layout.\n",
    })

    def build():
        em = new_emitter()
        code = build_pack("r", src, pack_db, BuildSettings(workers=1), BuildTools(emb), em.emit)
        assert code == 0
        return em

    build()
    em2 = build()  # no change
    assert [s for s in em2.snapshot() if s.tag == "EMBED_BATCH_REQUESTED"] == []
    assert_signal(em2, "BUILD_COMPLETE", sources_built=0, sources_unchanged=2, sources_removed=0)

    (src / "c.md").write_text("# Gamma\n\ngamma on replication.\n", encoding="utf-8")
    em3 = build()
    reads = [s.payload.get("rel_path") for s in em3.snapshot() if s.tag == "SOURCE_READ"]
    assert reads == ["c.md"]
