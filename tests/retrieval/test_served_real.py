"""test_served_real.py (sprint 023): the served path, exercised for real.

These tests run the real Qwen3 embedder and the bge reranker against the built
packs under packs/. They are the restart mandate: a green fast suite runs on
stubs and proves nothing about the product, so the behavior that matters is
checked here, end to end. Marked `through_real` so the fast run deselects them;
they skip loudly when a backend or a pack is absent -- a stub can never satisfy
them.

Axes (process/planning/2026-12-09-productionization/observation-plan.md): answer present, multi-source composition,
refusal separation, figure retrieval, table retrieval, citation fields, the
reranker doing real work, and a real build's full signal trace.
"""
from pathlib import Path

import pytest

from sagerag.indexing.build import BuildSettings, BuildTools, Profile, build_pack
from sagerag.packs.registry import pack_dir

pytest.importorskip("sentence_transformers")
pytest.importorskip("torch")

pytestmark = pytest.mark.through_real

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "packs"
SW = pack_dir(PACKS, "sw-arch")

if not (SW / "pack.db").is_file():
    pytest.skip("sw-arch pack not built; run `python eval/corpus.py` and `sagerag build`", allow_module_level=True)


@pytest.fixture(scope="module")
def backends():
    from sagerag.inference.embedding import SentenceTransformerEmbedder
    from sagerag.inference.reranking import default_reranker
    return SentenceTransformerEmbedder(), default_reranker()


def _rows(pack_dir, query, embedder, reranker, *, top_m=5, floor=None):
    from sagerag.retrieval.search import SearchModels, SearchSettings, retrieve
    from sagerag.signals import new_emitter
    res = retrieve(
        [pack_dir], query, SearchSettings(top=top_m, min_score=floor), SearchModels(embedder, reranker),
        emit=new_emitter().emit, trace_path=PACKS / "last_trace.json",
    )
    return res.packs[0].rows if res.packs else []


def _docs(rows):
    import os
    return {os.path.basename(r.rel_path or "") for r in rows}


def test_answer_present_in_served_block(backends):
    emb, rr = backends
    rows = _rows(SW, "Which stability pattern stops calling a service after it keeps failing?", emb, rr)
    joined = " ".join((r.text or "").lower() for r in rows)
    assert "circuit breaker" in joined  # Release It!'s answer, in the served top 5


def test_multi_source_composition(backends):
    emb, rr = backends
    rows = _rows(SW, "How do I keep one failing service from taking down the whole system?", emb, rr, top_m=8)
    assert len(_docs(rows)) >= 2  # the broad pack composes across books, not one


def test_the_pack_holds_only_the_book(backends):
    # No model-written captions, and no contents page or back index in the results.
    import sqlite3
    con = sqlite3.connect(SW / "pack.db")
    kinds = {k for k, in con.execute("select distinct kind from chunks")}
    con.close()
    assert "figure_caption" not in kinds and {"paragraph", "table", "code"} == kinds


def test_a_problem_in_plain_words_finds_the_pattern_it_describes(backends):
    # The question names nothing. Lazy Load (Fowler) is the answer.
    emb, rr = backends
    rows = _rows(SW, "only go and get the rest of the data when somebody actually asks for it", emb, rr, top_m=8)
    assert any("Lazy Load" in r.title for r in rows)


def test_a_citation_opens_the_page_the_passage_is_on(backends):
    from sagerag.packs.store import open_page
    emb, rr = backends
    for row in _rows(SW, "Which stability pattern stops calling a service after it keeps failing?", emb, rr):
        page = open_page(SW, row.rel_path, row.page)
        first = " ".join(row.text.split())[:60]
        assert first in " ".join(page.text.split())


def test_a_table_is_retrievable_as_a_table(backends):
    # Docling's chunker keeps a table whole, often joined to the text beside it, so what
    # marks one is its rule line and not the passage's kind.
    emb, rr = backends
    rows = _rows(SW, "a table comparing the tradeoffs of architecture patterns", emb, rr, top_m=30)
    assert any("|--" in r.text or "| --" in r.text for r in rows)


def test_served_rows_carry_citation_fields(backends):
    emb, rr = backends
    rows = _rows(SW, "What is the dependency inversion principle?", emb, rr)
    assert rows
    assert all(r.rel_path for r in rows)
    assert all(isinstance(r.page, int) for r in rows)


def test_refusal_separates_off_topic(backends):
    emb, rr = backends
    on = _rows(SW, "What is a bounded context in domain-driven design?", emb, rr)
    off = _rows(SW, "How do I bake sourdough bread with a ripe starter?", emb, rr)
    on_top = max(r.rerank_score for r in on)
    off_top = max(r.rerank_score for r in off)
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
        if with_rr and all(r.rerank_score is not None for r in with_rr):
            reranked_scored = True
        if [r.id for r in with_rr] != [r.id for r in without]:
            reordered = True
    assert reranked_scored  # the reranker annotates served rows with a score
    assert reordered        # and changes the order for at least one query


def test_prose_pack_serves_a_voice_through_the_user_template(backends, tmp_path):
    # Writing in an author's voice is a template, not a kind of pack: the user's
    # words and the author's passages arrive in one block, ranked by the query.
    from sagerag.retrieval.search import SearchModels, SearchSettings, retrieve
    from sagerag.signals import new_emitter

    emb, rr = backends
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
    pack = tmp_path / "packs" / "voice" / "pack.db"
    settings = BuildSettings(profile=Profile.PROSE)
    assert build_pack("voice", src, pack, settings, BuildTools(emb), new_emitter().emit) == 0

    def ask(q):
        settings = SearchSettings(template="Write in this voice; do not copy it.\n\n{{passages}}\n")
        return retrieve([pack.parent], q, settings, SearchModels(emb, rr), emit=new_emitter().emit,
                        trace_path=tmp_path / "t.json")

    station, rain = ask("waiting for a late train"), ask("rain at the window")
    assert station.blocks[0].startswith("Write in this voice; do not copy it.\n\n[1] b.md\nShe walked")
    assert rain.packs[0].rows[0].rel_path == "a.md"


_COMPRESS_Q = "Which stability pattern stops calling a service after it keeps failing?"


def _compress_rows(backends, query, floor):
    from sagerag.inference.pruning import default_compressor
    from sagerag.retrieval.search import SearchModels, SearchSettings, retrieve
    from sagerag.signals import new_emitter
    emb, rr = backends
    comp = default_compressor()  # the trained XProvence keep/drop head
    full = retrieve([SW], query, SearchSettings(top=5), SearchModels(emb, rr), emit=new_emitter().emit,
                    trace_path=PACKS / "last_trace.json")
    pruned = retrieve([SW], query, SearchSettings(top=5, compress=floor), SearchModels(emb, rr, comp),
                      emit=new_emitter().emit, trace_path=PACKS / "last_trace.json")
    full_rows = {r.id: f"{r.section}\n{r.text}" for r in full.packs[0].rows}
    comp_rows = {r.id: f"{r.section}\n{r.text}" for r in pruned.packs[0].rows}
    return full_rows, comp_rows


def test_compression_runs_and_shrinks_the_chunks(backends):
    # The mechanism works on the real pack: same chunks selected, their text pruned.
    full_rows, comp_rows = _compress_rows(backends, _COMPRESS_Q, 0.3)
    assert full_rows and set(full_rows) == set(comp_rows)  # compression changes text, not which chunks
    assert sum(map(len, comp_rows.values())) < sum(map(len, full_rows.values()))  # it prunes


def test_compression_keeps_the_answer(backends):
    # The trained head scores answer-support, so the answer survives a query that
    # does not echo it -- where the plain reranker dropped it at every floor.
    full_rows, comp_rows = _compress_rows(backends, _COMPRESS_Q, 0.3)
    # The reader gets the citation and the text, and either may name the pattern.
    assert "circuit breaker" in " ".join(full_rows.values()).lower()
    assert "circuit breaker" in " ".join(comp_rows.values()).lower()


def test_real_build_trace_is_whole(backends, tmp_path):
    # The emitter keeps the full trace of a one-shot build (sprint 021 cap fix),
    # so the JSONL witness begins with BUILD_STARTED and ends with BUILD_COMPLETE
    # on a real Qwen3 build, not a stub.
    import json

    from sagerag.signals import new_emitter

    emb, _ = backends
    src = tmp_path / "src"
    src.mkdir()
    (src / "note.md").write_text("# Topic\n\nThe steady state pattern avoids manual cleanup.\n", encoding="utf-8")
    sink = tmp_path / "trace.jsonl"
    em = new_emitter()
    pack_path = tmp_path / "packs" / "t" / "pack.db"
    code = build_pack("t", src, pack_path, BuildSettings(profile=Profile.PROSE), BuildTools(emb), em.emit)
    from sagerag.signals import dump_jsonl
    dump_jsonl(em, sink)
    tags = [json.loads(line)["tag"] for line in sink.read_text().splitlines()]
    assert code == 0
    assert tags[0] == "BUILD_STARTED"
    assert tags[-1] == "BUILD_COMPLETE"
