"""test_served_real.py (sprint 023): the served path, exercised for real.

These tests run the real Qwen3 embedder and the bge reranker against the built
packs under packs/. They are the restart mandate: a green fast suite runs on
stubs and proves nothing about the product, so the behavior that matters is
checked here, end to end. Marked `through_real` so the fast run deselects them;
they skip loudly when a backend or a pack is absent -- a stub can never satisfy
them.

Axes (plans/observation-plan.md): answer present, multi-source composition,
refusal separation, figure retrieval, table retrieval, citation fields, the
reranker doing real work, and a real build's full signal trace.
"""
from pathlib import Path

import pytest

pytest.importorskip("sentence_transformers")
pytest.importorskip("torch")

pytestmark = pytest.mark.through_real

ROOT = Path(__file__).resolve().parent.parent
PACKS = ROOT / "packs"
SW = PACKS / "sw-arch.knowledge"

if not (SW / "pack.db").is_file():
    pytest.skip("sw-arch pack not built; run `stylerag fetch` and `stylerag build`", allow_module_level=True)


@pytest.fixture(scope="module")
def backends():
    from stylerag.embedding import SentenceTransformerEmbedder
    from stylerag.reranking import default_reranker
    return SentenceTransformerEmbedder(), default_reranker()


def _rows(pack_dir, query, embedder, reranker, *, top_m=5, floor=None):
    from stylerag.retrieval import retrieve
    from stylerag.signals import new_emitter
    res = retrieve(
        [pack_dir], query, emit=new_emitter().emit, embedder=embedder, reranker=reranker,
        trace_path=PACKS / "last_trace.json", top_m=top_m, rerank_min_score=floor,
    )
    return res.packs[0].rows if res.packs else []


def _docs(rows):
    import os
    return {os.path.basename(r.get("rel_path") or "") for r in rows}


def test_answer_present_in_served_block(backends):
    emb, rr = backends
    rows = _rows(SW, "Which stability pattern stops calling a service after it keeps failing?", emb, rr)
    joined = " ".join((r.get("text") or "").lower() for r in rows)
    assert "circuit breaker" in joined  # Release It!'s answer, in the served top 5


def test_multi_source_composition(backends):
    emb, rr = backends
    rows = _rows(SW, "How do I keep one failing service from taking down the whole system?", emb, rr, top_m=8)
    assert len(_docs(rows)) >= 2  # the broad pack composes across books, not one


def test_figure_caption_is_retrievable(backends):
    emb, rr = backends
    rows = _rows(SW, "a class diagram showing the relationships between objects", emb, rr, top_m=20)
    assert any(r.get("kind") == "figure_caption" for r in rows)


def test_table_chunk_is_retrievable(backends):
    import sqlite3
    con = sqlite3.connect(SW / "pack.db")
    n_tables = con.execute("select count(*) from chunks where kind='table'").fetchone()[0]
    con.close()
    assert n_tables > 0  # the extractor lifted tables into their own chunks
    emb, rr = backends
    rows = _rows(SW, "a table comparing the tradeoffs of architecture patterns", emb, rr, top_m=30)
    assert any(r.get("kind") == "table" for r in rows)


def test_served_rows_carry_citation_fields(backends):
    emb, rr = backends
    rows = _rows(SW, "What is the dependency inversion principle?", emb, rr)
    assert rows
    assert all(r.get("rel_path") for r in rows)
    assert all(isinstance(r.get("page"), int) for r in rows)


def test_refusal_separates_off_topic(backends):
    emb, rr = backends
    on = _rows(SW, "What is a bounded context in domain-driven design?", emb, rr)
    off = _rows(SW, "How do I bake sourdough bread with a ripe starter?", emb, rr)
    on_top = max(r["rerank_score"] for r in on)
    off_top = max(r["rerank_score"] for r in off)
    assert off_top < on_top  # the cross-encoder scores off-topic below on-topic
    # a floor set between the two refuses the off-topic query and keeps the on-topic one
    floor = (on_top + off_top) / 2
    assert _rows(SW, "How do I bake sourdough bread with a ripe starter?", emb, rr, floor=floor) == []
    assert _rows(SW, "What is a bounded context in domain-driven design?", emb, rr, floor=floor)


def test_reranker_does_real_work(backends):
    emb, rr = backends
    queries = [
        "a pattern that represents an operation performed on the elements of an object structure",
        "which principle says software should be open for extension but closed for modification",
        "how a B-tree stores data on disk",
    ]
    reranked_scored = False
    reordered = False
    for q in queries:
        with_rr = _rows(SW, q, emb, rr, top_m=5)
        without = _rows(SW, q, emb, None, top_m=5)
        if with_rr and all("rerank_score" in r for r in with_rr):
            reranked_scored = True
        if [r["id"] for r in with_rr] != [r["id"] for r in without]:
            reordered = True
    assert reranked_scored  # the reranker annotates served rows with a score
    assert reordered        # and changes the order for at least one query


def test_style_pack_serves_voice_on_real_backend(backends, tmp_path):
    # Build a real style pack from prose with the real Qwen3 embedder, then serve
    # it: the STYLE_CONTEXT block carries the author's voice note and real
    # exemplars, and the sample does not change with the query (voice is topic-
    # independent). No style pack had ever been built before this test.
    from stylerag.build import build_pack
    from stylerag.retrieval import retrieve
    from stylerag.signals import new_emitter

    emb, _ = backends
    src = tmp_path / "voice"
    src.mkdir()
    (src / "a.md").write_text(
        "The rain kept on. He sat by the window and said nothing. "
        "The coffee went cold. Somewhere a dog barked, then stopped.\n",
        encoding="utf-8",
    )
    (src / "b.md").write_text(
        "She walked to the station. The train was late. She waited. "
        "The light turned gray, then dark, and still no train came.\n",
        encoding="utf-8",
    )
    pack = tmp_path / "packs" / "voice.style" / "pack.db"
    code = build_pack(
        pack_name="voice", pack_type="style", source_dir=src, pack_path=pack,
        emit=new_emitter().emit, embedder=emb, profile="prose",
        description="Plain, flat, declarative. Short sentences; concrete nouns.",
    )
    assert code == 0
    assert (pack.parent / "profile.md").is_file()
    r1 = retrieve([pack.parent], "anything at all", emit=new_emitter().emit,
                  embedder=emb, trace_path=tmp_path / "t1.json")
    r2 = retrieve([pack.parent], "a wholly different query", emit=new_emitter().emit,
                  embedder=emb, trace_path=tmp_path / "t2.json")
    block = r1.blocks[0]
    assert block.startswith("STYLE_CONTEXT")
    assert "Plain, flat, declarative" in block            # the author's voice note
    assert "Examples:" in block
    assert "The rain kept on." in block or "She walked to the station." in block  # real exemplars
    assert [r["id"] for r in r1.packs[0].rows] == [r["id"] for r in r2.packs[0].rows]  # query-independent


_COMPRESS_Q = "Which stability pattern stops calling a service after it keeps failing?"


def _compress_rows(backends, query, floor):
    from stylerag.retrieval import retrieve
    from stylerag.signals import new_emitter
    emb, rr = backends
    full = retrieve([SW], query, emit=new_emitter().emit, embedder=emb, reranker=rr,
                    trace_path=PACKS / "last_trace.json", top_m=5)
    comp = retrieve([SW], query, emit=new_emitter().emit, embedder=emb, reranker=rr,
                    trace_path=PACKS / "last_trace.json", top_m=5, compress_min_score=floor)
    full_rows = {r["id"]: r["text"] for r in full.packs[0].rows}
    comp_rows = {r["id"]: r["text"] for r in comp.packs[0].rows}
    return full_rows, comp_rows


def test_compression_runs_and_shrinks_the_chunks(backends):
    # The mechanism works on the real pack: same chunks selected, their text pruned.
    full_rows, comp_rows = _compress_rows(backends, _COMPRESS_Q, 0.5)
    assert full_rows and set(full_rows) == set(comp_rows)  # compression changes text, not which chunks
    assert sum(map(len, comp_rows.values())) < sum(map(len, full_rows.values()))  # it prunes


@pytest.mark.xfail(strict=True, reason=(
    "Extractive compression with the plain bge reranker scores each sentence on how it "
    "echoes the query, not on whether it states the answer. When the question does not "
    "repeat the answer's words, the answer sentence scores low and is pruned -- measured "
    "on sw-arch, the 'circuit breaker' answer drops at every floor from 0.02 to 0.5. Safe "
    "compression needs the trained Provence/XProvence keep-drop head, not the plain reranker."))
def test_compression_keeps_the_answer(backends):
    full_rows, comp_rows = _compress_rows(backends, _COMPRESS_Q, 0.5)
    assert "circuit breaker" in " ".join(full_rows.values()).lower()
    assert "circuit breaker" in " ".join(comp_rows.values()).lower()


def test_real_build_trace_is_whole(backends, tmp_path):
    # The emitter keeps the full trace of a one-shot build (sprint 021 cap fix),
    # so the JSONL witness begins with BUILD_STARTED and ends with BUILD_COMPLETE
    # on a real Qwen3 build, not a stub.
    import json
    from stylerag.build import build_pack
    from stylerag.signals import new_emitter

    emb, _ = backends
    src = tmp_path / "src"
    src.mkdir()
    (src / "note.md").write_text("# Topic\n\nThe steady state pattern avoids manual cleanup.\n", encoding="utf-8")
    sink = tmp_path / "trace.jsonl"
    em = new_emitter()
    code = build_pack(
        pack_name="t", pack_type="knowledge", source_dir=src,
        pack_path=tmp_path / "packs" / "t.knowledge" / "pack.db",
        emit=em.emit, embedder=emb, profile="prose",
    )
    from stylerag.signals import dump_jsonl
    dump_jsonl(em, sink)
    tags = [json.loads(line)["tag"] for line in sink.read_text().splitlines()]
    assert code == 0
    assert tags[0] == "BUILD_STARTED"
    assert tags[-1] == "BUILD_COMPLETE"
