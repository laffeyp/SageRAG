"""End-to-end test: build the fixture knowledge pack, capture the trace, assert both
the trace (against the locked vocabulary, signals/0.2.json) and the artifacts (pack.db, pack.json).

The embedder is a deterministic stub Embedder passed into build_pack; no backend is used.
"""
import hashlib
import json
import random
from pathlib import Path

import pytest

from stylerag.build import build_pack
from stylerag.schema import connect
from stylerag.signals import (
    assert_no_signal,
    assert_signal,
    dump_jsonl,
    load_vocabulary,
    new_emitter,
)

FIXTURES = Path(__file__).parent / "fixtures" / "knowledge"
DIM = 768


class StubEmbedder:
    """Embedder-shaped stub: deterministic 768-dim vectors, a fixed function of each text's sha256."""

    model = "stub"
    adapter = "stub"

    def __call__(self, texts):
        out = []
        for t in texts:
            seed = int.from_bytes(hashlib.sha256(t.encode("utf-8")).digest()[:8], "big")
            rng = random.Random(seed)
            out.append([rng.uniform(-1.0, 1.0) for _ in range(DIM)])
        return out


stub = StubEmbedder()


class BoomEmbedder:
    model = "boom"
    adapter = "stub"

    def __call__(self, texts):
        raise ConnectionError("backend unreachable")


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("build")
    pack_path = tmp / "packs" / "demo.knowledge" / "pack.db"
    em = new_emitter()
    code = build_pack(
        pack_name="demo",
        pack_type="knowledge",
        source_dir=FIXTURES,
        pack_path=pack_path,
        emit=em.emit,
        embedder=stub,
    )
    trace_path = tmp / "trace.jsonl"
    dump_jsonl(em, trace_path)
    return {"em": em, "code": code, "pack_path": pack_path, "trace_path": trace_path}


def _sigs(run, tag):
    return [s for s in run["em"].snapshot() if s.tag == tag]


def test_stub_is_deterministic_and_768_dim():
    a, b = stub(["x", "y"]), stub(["x", "y"])
    assert a == b
    assert len(a[0]) == DIM and a[0] != a[1]


def test_exit_code_is_2_one_file_skipped(run):
    assert run["code"] == 2


def test_trace_signals(run):
    em = run["em"]
    assert_signal(em, "BUILD_STARTED", pack_name="demo", pack_type="knowledge")
    assert len(_sigs(run, "SOURCE_READ")) == 3
    chunked = _sigs(run, "SOURCE_CHUNKED")
    assert len(chunked) == 2
    assert all(s.payload["chunk_count"] >= 1 for s in chunked)
    assert {s.payload["rel_path"] for s in chunked} == {"architecture.md", "events.md"}
    skipped = _sigs(run, "SOURCE_SKIPPED")
    assert len(skipped) == 1
    assert_signal(em, "SOURCE_SKIPPED", rel_path="blob.bin", reason="no_extractor")
    extracted = _sigs(run, "SOURCE_EXTRACTED")
    assert {s.payload["rel_path"] for s in extracted} == {"architecture.md", "events.md"}
    assert all(s.payload["engine"] == "text" for s in extracted)
    assert_signal(em, "SOURCE_EXTRACTED", rel_path="architecture.md", engine="text", table_count=0, figure_count=0)
    assert_signal(em, "EMBED_BATCH_REQUESTED", model="stub")
    assert_signal(em, "EMBED_BATCH_RETURNED", dim=768)
    assert_signal(em, "PACK_WRITTEN")
    assert_signal(em, "BUILD_COMPLETE", exit_code=2)
    assert_no_signal(em, "SOURCE_UNCHANGED")
    assert_no_signal(em, "EMBED_FAILED")


def test_trace_invariants(run):
    sigs = run["em"].snapshot()
    vocab = load_vocabulary()
    build_tags = [s.tag for s in sigs if s.category in ("build", "embed")]
    assert build_tags[0] == "BUILD_STARTED"
    assert [s.tag for s in sigs].count("BUILD_COMPLETE") == 1
    assert sigs[-1].tag == "BUILD_COMPLETE"
    done = sigs[-1].payload
    assert done["sources_built"] + done["sources_unchanged"] + done["sources_skipped"] == 3
    assert done["sources_unchanged"] == 0
    assert {s.tag for s in sigs} <= set(vocab.tags())

    # per-file exclusivity and read-before-outcome ordering
    order = [(s.tag, s.payload.get("rel_path")) for s in sigs]
    for rel in ("architecture.md", "events.md", "blob.bin"):
        outcomes = [t for t, r in order if r == rel and t in ("SOURCE_CHUNKED", "SOURCE_SKIPPED")]
        assert len(outcomes) == 1
        assert order.index(("SOURCE_READ", rel)) < order.index((outcomes[0], rel))

    # each EMBED_BATCH_REQUESTED is followed by one RETURNED, batch sizes within 1..64
    embed_tags = [s for s in sigs if s.tag.startswith("EMBED_")]
    for i in range(0, len(embed_tags), 2):
        assert embed_tags[i].tag == "EMBED_BATCH_REQUESTED"
        assert embed_tags[i + 1].tag == "EMBED_BATCH_RETURNED"
        assert 1 <= embed_tags[i].payload["batch_size"] <= 64
        assert embed_tags[i].payload["batch_size"] == embed_tags[i + 1].payload["batch_size"]


def test_jsonl_roundtrip_matches_emitter(run):
    rows = [json.loads(line) for line in run["trace_path"].read_text().splitlines()]
    assert [r["tag"] for r in rows] == [s.tag for s in run["em"].snapshot()]
    assert rows[0]["tag"] == "BUILD_STARTED" and rows[-1]["tag"] == "BUILD_COMPLETE"
    assert rows[-1]["exit_code"] == 2


def test_pack_db_artifacts(run):
    chunk_total = sum(s.payload["chunk_count"] for s in _sigs(run, "SOURCE_CHUNKED"))
    assert chunk_total >= 2
    assert run["pack_path"].exists()
    conn = connect(run["pack_path"])
    try:
        n_chunks = conn.execute("SELECT count(*) FROM chunks").fetchone()[0]
        n_vec = conn.execute("SELECT count(*) FROM vec_chunks").fetchone()[0]
        n_src = conn.execute("SELECT count(*) FROM sources").fetchone()[0]
        assert n_chunks == chunk_total
        assert n_vec == n_chunks
        assert n_src == 2
        kinds = {r[0] for r in conn.execute("SELECT kind FROM chunks")}
        assert kinds == {"paragraph"}
        assert conn.execute("SELECT count(*) FROM figures").fetchone()[0] == 0
        hit = conn.execute(
            "SELECT c.id, c.text FROM fts_chunks f JOIN chunks c ON c.id = f.rowid "
            "WHERE fts_chunks MATCH 'zephyrine'"
        ).fetchall()
        assert len(hit) >= 1 and all("zephyrine" in t for _, t in hit)
        miss = conn.execute(
            "SELECT count(*) FROM fts_chunks WHERE fts_chunks MATCH 'nonexistentword'"
        ).fetchone()[0]
        assert miss == 0
    finally:
        conn.close()


def test_pack_json_matches_trace(run):
    pj = json.loads((run["pack_path"].parent / "pack.json").read_text())
    written = assert_signal(run["em"], "PACK_WRITTEN").payload
    done = assert_signal(run["em"], "BUILD_COMPLETE").payload
    assert pj["name"] == "demo" and pj["type"] == "knowledge"
    assert pj["embedding"] == {"model": "stub", "adapter": "stub", "dim": 768}
    assert pj["chunking"] == {
        "strategy": "heading_aware", "profile": "technical",
        "target_tokens": 700, "overlap": 0.15, "tokenizer": "cl100k_base",
    }
    assert pj["retrieval"] == {"dense_k": 30, "keyword_k": 30, "rrf_k": 60, "top_m": 8}
    assert pj["built_at"]
    assert pj["source_count"] == written["source_count"] == done["sources_built"] == 2
    assert pj["chunk_count"] == written["chunk_count"] == done["chunk_count"]


def test_embed_failure_exits_1(tmp_path):
    em = new_emitter()

    code = build_pack(
        pack_name="demo", pack_type="knowledge", source_dir=FIXTURES,
        pack_path=tmp_path / "demo.knowledge" / "pack.db", emit=em.emit, embedder=BoomEmbedder(),
    )
    assert code == 1
    assert_signal(em, "EMBED_FAILED", model="boom")
    assert_signal(em, "BUILD_COMPLETE", exit_code=1)
    assert_no_signal(em, "PACK_WRITTEN")


def test_missing_source_dir_exits_1(tmp_path):
    em = new_emitter()
    code = build_pack(
        pack_name="demo", pack_type="knowledge", source_dir=tmp_path / "nope",
        pack_path=tmp_path / "demo.knowledge" / "pack.db", emit=em.emit, embedder=stub,
    )
    assert code == 1
    assert_signal(em, "BUILD_COMPLETE", exit_code=1)
