"""retrieve (spec section 5): deterministic stub-embedder tests plus one real-Ollama pack.

Stub vectors are fixed by marker word so the dense ranking is hand-computable:
alpha=e1, beta=e2, gamma=e3, delta=e4 (dim 4); the query "storage beta" maps to
Q = [0.3, 1.0, 0.2, 0.0].

Knowledge pack (chunk ids follow sorted rel_path order, one chunk per file):
  1 a.md "Alpha"  "alpha notes on storage."                       vec e1
  2 b.md "Beta"   "beta notes on storage engines and storage ..." vec e2
  3 c.md "Gamma"  "gamma notes on indexing."                      vec e3
  4 d.md "Delta"  "delta notes unrelated."                        vec e4
Squared L2 distance to Q: c2 = 0.3^2+0.2^2 = 0.13; c1 = 0.49+1+0.04 = 1.53;
c3 = 0.09+1+0.64 = 1.73; c4 = 0.09+1+0.04+1 = 2.13. Dense rank: 2, 1, 3, 4.
Keyword "storage" OR "beta" matches c1 (storage) and c2 (beta, storage x2): c2 outranks c1.
RRF (k=60): c2 = 1/61+1/61 = 0.032787; c1 = 1/62+1/62 = 0.032258; c3 = 1/63; c4 = 1/64.
Fused order 2, 1, 3, 4; top_m=3 keeps [2, 1, 3].

Style pack (ids 1..3): 1 "beta voice, short sentences."; 2 "alpha voice, long winding
sentences."; 3 "gamma voice." A style pack serves a representative sample of its exemplars
by id, independent of the query -- no query embed, no dense or keyword search, no fusion.
The sample of top_m=3 over 3 chunks is [1, 2, 3], each carrying score 0.
"""
import json
import urllib.request

import pytest

from stylerag.build import build_pack
from stylerag.embedding import OllamaEmbedder
from stylerag.retrieval import fts_query, retrieve
from stylerag.signals import assert_no_signal, assert_signal, new_emitter

QUERY = "storage beta"
MARKERS = {"alpha": [1, 0, 0, 0], "beta": [0, 1, 0, 0], "gamma": [0, 0, 1, 0], "delta": [0, 0, 0, 1]}
Q_VEC = [0.3, 1.0, 0.2, 0.0]


class StubEmbedder:
    model = "stub"
    adapter = "stub"

    def __call__(self, texts):
        out = []
        for t in texts:
            if t == QUERY:
                out.append(list(Q_VEC))
                continue
            low = t.lower()
            hit = next((v for k, v in MARKERS.items() if k in low), [0, 0, 0, 0])
            out.append([float(x) for x in hit])
        return out


class BoomEmbedder:
    model = "boom"
    adapter = "stub"

    def __call__(self, texts):
        raise ConnectionError("backend unreachable")


def _write(dirpath, files):
    dirpath.mkdir(parents=True, exist_ok=True)
    for name, body in files.items():
        (dirpath / name).write_text(body, encoding="utf-8")
    return dirpath


def _build(tmp, name, ptype, files, embedder):
    src = _write(tmp / f"src-{name}", files)
    pack_dir = tmp / "packs" / f"{name}.{ptype}"
    code = build_pack(
        pack_name=name, pack_type=ptype, source_dir=src, pack_path=pack_dir / "pack.db",
        emit=new_emitter().emit, embedder=embedder,
    )
    assert code == 0
    return pack_dir


KNOWLEDGE_FILES = {
    "a.md": "# Alpha\n\nalpha notes on storage.\n",
    "b.md": "# Beta\n\nbeta notes on storage engines and storage layout.\n",
    "c.md": "# Gamma\n\ngamma notes on indexing.\n",
    "d.md": "# Delta\n\ndelta notes unrelated.\n",
}
STYLE_FILES = {
    "s1.md": "# One\n\nbeta voice, short sentences.\n",
    "s2.md": "# Two\n\nalpha voice, long winding sentences.\n",
    "s3.md": "# Three\n\ngamma voice.\n",
}


@pytest.fixture(scope="module")
def packs(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("retrieve")
    stub = StubEmbedder()
    return {
        "tmp": tmp,
        "knowledge": _build(tmp, "kn", "knowledge", KNOWLEDGE_FILES, stub),
        "style": _build(tmp, "st", "style", STYLE_FILES, stub),
    }


@pytest.fixture(scope="module")
def run(packs):
    em = new_emitter()
    trace_path = packs["tmp"] / "last_trace.json"
    res = retrieve(
        [packs["knowledge"], packs["style"]], QUERY, emit=em.emit,
        embedder=StubEmbedder(), trace_path=trace_path, top_m=3,
    )
    return {"em": em, "res": res, "trace_path": trace_path}


def test_trace_order(run):
    tags = [s.tag for s in run["em"].snapshot()]
    # The knowledge pack runs the full embed->rank->fuse path; the style pack only
    # builds a block -- it serves a query-independent sample, with no embed, rank, or fuse.
    knowledge_pack = ["QUERY_EMBEDDED", "DENSE_RANKED", "KEYWORD_RANKED", "RESULTS_FUSED", "CONTEXT_BLOCK_BUILT"]
    assert tags == ["QUERY_RECEIVED"] + knowledge_pack + ["CONTEXT_BLOCK_BUILT"] + ["RETRIEVE_COMPLETE"]
    assert_signal(run["em"], "QUERY_RECEIVED", query_chars=len(QUERY), packs=["kn", "st"])
    assert_signal(run["em"], "QUERY_EMBEDDED", dim=4, model="stub")
    assert_signal(run["em"], "DENSE_RANKED", pack_name="kn", candidate_count=4)
    assert_signal(run["em"], "KEYWORD_RANKED", pack_name="kn", candidate_count=2)
    assert_signal(run["em"], "RESULTS_FUSED", pack_name="kn", fused_count=4, top_m=3)
    assert_signal(run["em"], "CONTEXT_BLOCK_BUILT", pack_name="kn", pack_type="knowledge",
                  block_kind="KNOWLEDGE_CONTEXT", chunk_count=3)
    assert_signal(run["em"], "CONTEXT_BLOCK_BUILT", pack_name="st", pack_type="style",
                  block_kind="STYLE_CONTEXT", chunk_count=3)
    done = assert_signal(run["em"], "RETRIEVE_COMPLETE", block_count=2)
    assert done.payload["trace_path"] == str(run["trace_path"])


def test_rrf_ordering_pinned(run):
    kn, st = run["res"].packs
    assert [r["id"] for r in kn.rows] == [2, 1, 3]
    assert kn.rows[0]["score"] == pytest.approx(2 / 61)
    assert kn.rows[1]["score"] == pytest.approx(2 / 62)
    assert kn.rows[2]["score"] == pytest.approx(1 / 63)
    assert [r["id"] for r in st.rows] == [1, 2, 3]  # representative sample by id, not query-ranked
    assert all(r["score"] == 0.0 for r in st.rows)


def test_last_trace_json(run):
    trace = json.loads(run["trace_path"].read_text())
    assert trace["query"] == QUERY
    kn, st = trace["packs"]
    assert kn["pack_name"] == "kn" and st["pack_name"] == "st"
    assert [(d["id"], d["rank"]) for d in kn["dense"]] == [(2, 1), (1, 2), (3, 3), (4, 4)]
    assert kn["dense"][0]["distance"] == pytest.approx(0.13 ** 0.5, rel=1e-4)
    assert [(k["id"], k["rank"]) for k in kn["keyword"]] == [(2, 1), (1, 2)]
    assert all(k["bm25"] < 0 for k in kn["keyword"])
    assert [f["id"] for f in kn["fused"]] == [2, 1, 3]
    assert kn["returned"] == [2, 1, 3]
    assert st["dense"] == [] and st["keyword"] == [] and st["fused"] == []  # style ranks nothing
    assert st["returned"] == [1, 2, 3]


def test_knowledge_style_split(run):
    res = run["res"]
    kn_block, st_block = res.blocks
    assert [p.block_kind for p in res.packs] == ["KNOWLEDGE_CONTEXT", "STYLE_CONTEXT"]
    assert kn_block != st_block
    assert kn_block.startswith("KNOWLEDGE_CONTEXT (pack: kn)\nUse these passages as fact. Do not assert beyond them.\n")
    assert "[1] b.md > Beta\nbeta notes on storage engines and storage layout." in kn_block
    assert "[2] a.md > Alpha\nalpha notes on storage." in kn_block
    assert "[3] c.md > Gamma" in kn_block
    assert "STYLE_CONTEXT" not in kn_block and "Examples:" not in kn_block
    assert st_block.startswith("STYLE_CONTEXT (pack: st)\nMatch this voice. Do not use it as fact; do not copy its wording.\n")
    assert "Examples:\n[1] beta voice, short sentences.\n[2] alpha voice, long winding sentences." in st_block
    assert "KNOWLEDGE_CONTEXT" not in st_block and "rel_path" not in st_block


def test_style_without_profile_omits_profile_paragraph(run):
    st_block = run["res"].blocks[1]
    lines = st_block.split("\n")
    assert lines[2] == "" and lines[3] == "Examples:"


def test_style_profile_included_when_present(packs, tmp_path):
    (packs["style"] / "profile.md").write_text("Short, dry sentences.", encoding="utf-8")
    try:
        res = retrieve([packs["style"]], QUERY, emit=new_emitter().emit, embedder=StubEmbedder(),
                       trace_path=tmp_path / "t.json")
    finally:
        (packs["style"] / "profile.md").write_text("", encoding="utf-8")  # blank profile is ignored
    assert "Match this voice.\n" not in res.blocks[0]
    assert "\n\nShort, dry sentences.\n\nExamples:" in res.blocks[0]


def test_no_new_tags_and_no_unanswered_on_success(run):
    assert_no_signal(run["em"], "QUERY_UNANSWERED")
    assert_no_signal(run["em"], "QUERY_EMBED_FAILED")


def test_empty_pack_list_is_unanswered(tmp_path):
    em = new_emitter()
    res = retrieve([], QUERY, emit=em.emit, embedder=StubEmbedder(), trace_path=tmp_path / "t.json")
    assert [s.tag for s in em.snapshot()] == ["QUERY_RECEIVED", "QUERY_UNANSWERED"]
    assert res.blocks == [] and res.packs == []


def test_unbuilt_pack_is_unanswered(tmp_path):
    (tmp_path / "ghost.knowledge").mkdir()
    em = new_emitter()
    res = retrieve([tmp_path / "ghost.knowledge", tmp_path / "missing"], QUERY, emit=em.emit,
                   embedder=StubEmbedder(), trace_path=tmp_path / "t.json")
    assert_signal(em, "QUERY_UNANSWERED")
    assert_no_signal(em, "RETRIEVE_COMPLETE")
    assert res.blocks == []


def test_embed_failure_skips_pack_and_completes(packs, tmp_path):
    em = new_emitter()
    res = retrieve([packs["knowledge"]], QUERY, emit=em.emit, embedder=BoomEmbedder(),
                   trace_path=tmp_path / "t.json")
    failed = assert_signal(em, "QUERY_EMBED_FAILED", model="boom")
    assert "backend unreachable" in failed.payload["reason"]
    assert_no_signal(em, "DENSE_RANKED")
    assert_no_signal(em, "CONTEXT_BLOCK_BUILT")
    assert_signal(em, "RETRIEVE_COMPLETE", block_count=0)
    assert res.blocks == []


def test_embed_failure_does_not_block_other_packs(packs, tmp_path):
    class FailsOnKnowledgeDim:  # dim 3 mismatches the 4-dim packs: that pack fails, not the run
        model = "short"
        adapter = "stub"

        def __call__(self, texts):
            return [[0.0, 0.0, 0.0] for _ in texts]

    em = new_emitter()
    retrieve([packs["knowledge"], packs["style"]], QUERY, emit=em.emit,
             embedder=FailsOnKnowledgeDim(), trace_path=tmp_path / "t.json")
    reason = assert_signal(em, "QUERY_EMBED_FAILED", model="short").payload["reason"]
    assert "dim" in reason


@pytest.mark.parametrize(
    "raw",
    ['the C-store design', 'say "hello', "foo AND", "NEAR(x", "a-b-c", "NOT", "'", "***", ""],
)
def test_hostile_queries_do_not_raise(packs, tmp_path, raw):
    em = new_emitter()
    retrieve([packs["knowledge"]], raw, emit=em.emit, embedder=StubEmbedder(),
             trace_path=tmp_path / "t.json")
    assert_signal(em, "RETRIEVE_COMPLETE", block_count=1)


def test_fts_query_rule():
    assert fts_query("the C-store design") == '"C" OR "store" OR "design"'  # "the" dropped
    assert fts_query('say "hello') == '"say" OR "hello"'
    assert fts_query("foo AND") == '"foo"'  # "and" is a stopword
    assert fts_query("***") == ""
    assert fts_query("the of to in on") == '"the" OR "of" OR "to" OR "in" OR "on"'  # all stopwords: keep all


def test_hyphenated_term_still_matches(packs, tmp_path):
    em = new_emitter()
    retrieve([packs["knowledge"]], "delta-unrelated", emit=em.emit, embedder=StubEmbedder(),
             trace_path=tmp_path / "t.json")
    assert_signal(em, "KEYWORD_RANKED", pack_name="kn", candidate_count=1)


# ---- real Ollama (one tiny pack; seconds) ----

REAL_MODEL = "embeddinggemma-2:latest"


def _ollama_has(model):
    try:
        with urllib.request.urlopen("http://localhost:11434/api/tags", timeout=2) as r:
            names = {m["name"] for m in json.loads(r.read())["models"]}
        return model in names
    except Exception:
        return False


@pytest.mark.skipif(not _ollama_has(REAL_MODEL), reason=f"Ollama or {REAL_MODEL} not available")
def test_real_ollama_retrieve_returns_chunk_with_known_term(tmp_path):
    files = {
        "ocean.md": "# Ocean\n\nTides rise and fall with the moon. Salt water covers most of the planet.\n",
        "baking.md": "# Baking\n\nSourdough needs a ripe starter, flour, water, and a long slow rise.\n",
        "orbits.md": "# Orbits\n\nThe quasarflux anomaly appears when a probe crosses the heliopause.\n",
        "gardens.md": "# Gardens\n\nTomatoes want full sun and steady watering through the summer.\n",
    }
    emb = OllamaEmbedder(model=REAL_MODEL)
    pack_dir = _build(tmp_path, "real", "knowledge", files, emb)
    em = new_emitter()
    trace_path = tmp_path / "last_trace.json"
    res = retrieve([pack_dir], "quasarflux", emit=em.emit, trace_path=trace_path, top_m=3)
    assert_signal(em, "QUERY_EMBEDDED", model=REAL_MODEL)
    assert_signal(em, "RETRIEVE_COMPLETE", block_count=1)
    trace = json.loads(trace_path.read_text())["packs"][0]
    hit = res.packs[0].rows[0]
    assert "quasarflux" in hit["text"] and hit["rel_path"] == "orbits.md"
    assert hit["id"] in trace["returned"]
    assert trace["keyword"][0]["id"] == hit["id"]
    assert "[1] orbits.md > Orbits" in res.blocks[0] and "quasarflux anomaly" in res.blocks[0]
