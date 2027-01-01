"""Compression: Provence's method on the reranker SageRAG ships.

Unit tests on prune_text, then one wiring test that a retrieve with a
compression floor prunes the returned chunk to its query-relevant sentences.
"""
import hashlib
import random

from sagerag.indexing.build import BuildSettings, BuildTools, Profile, build_pack
from sagerag.inference.embedding import Embedder
from sagerag.inference.pruning import prune_text, split_sentences
from sagerag.retrieval.search import SearchModels, SearchSettings, retrieve
from sagerag.signals import new_emitter

DIM = 768


class KeepWordReranker:
    """Scores a passage high when it contains 'keep', low otherwise -- a stand-in
    for the cross-encoder so pruning is hand-checkable."""

    model = "kw"
    adapter = "stub"

    def __call__(self, query, passages):
        return [5.0 if "keep" in p.lower() else -5.0 for p in passages]


class StubEmbedder(Embedder):
    model = "stub"
    adapter = "stub"

    def __call__(self, texts):
        out = []
        for t in texts:
            seed = int.from_bytes(hashlib.sha256(t.encode("utf-8")).digest()[:8], "big")
            rng = random.Random(seed)
            out.append([rng.uniform(-1.0, 1.0) for _ in range(DIM)])
        return out


class StubCompressor:
    """A compressor-shaped stub: keep the sentences containing 'keep'."""

    model = "stub"
    adapter = "stub"

    def prune(self, query, text, floor, title=None):
        kept = " ".join(s for s in split_sentences(text) if "keep" in s.lower())
        return kept or text


def test_split_sentences():
    assert split_sentences("A cat. B dog! C fish?") == ["A cat.", "B dog!", "C fish?"]
    assert split_sentences("  one only  ") == ["one only"]


def test_prune_keeps_above_threshold_drops_below():
    text = "Drop this first. Keep this middle one. Drop this last."
    out = prune_text(KeepWordReranker(), "q", text, min_score=0.0)
    assert out == "Keep this middle one."


def test_prune_preserves_order_of_kept_sentences():
    text = "Keep one here. Drop the middle. Keep two here."
    out = prune_text(KeepWordReranker(), "q", text, min_score=0.0)
    assert out == "Keep one here. Keep two here."


def test_prune_never_empties_a_chunk():
    text = "Drop one. Drop two."  # both below the floor
    out = prune_text(KeepWordReranker(), "q", text, min_score=0.0)
    assert out in ("Drop one.", "Drop two.")  # the top-scoring sentence is always kept


def test_prune_leaves_single_sentence_unchanged():
    assert prune_text(KeepWordReranker(), "q", "Only one sentence.", min_score=0.0) == "Only one sentence."


def _build_pack(tmp_path):
    src = tmp_path / "corpus"
    src.mkdir()
    (src / "doc.md").write_text(
        "# Doc\n\nDrop this opening line. Keep this answer sentence. Drop this trailing line.\n",
        encoding="utf-8",
    )
    pack = tmp_path / "packs" / "kn" / "pack.db"
    settings = BuildSettings(profile=Profile.PROSE)
    build_pack("kn", src, pack, settings, BuildTools(StubEmbedder()), new_emitter().emit)
    return pack.parent


def test_retrieve_compresses_when_floor_and_compressor_set(tmp_path):
    pack_dir = _build_pack(tmp_path)
    emb = StubEmbedder()
    off = retrieve([pack_dir], "the answer", SearchSettings(), SearchModels(emb), emit=new_emitter().emit,
                   trace_path=tmp_path / "a.json")
    on = retrieve([pack_dir], "the answer", SearchSettings(compress=0.5), SearchModels(emb, pruner=StubCompressor()),
                  emit=new_emitter().emit, trace_path=tmp_path / "b.json")
    off_text = off.packs[0].rows[0].text
    on_text = on.packs[0].rows[0].text
    assert "Drop this opening line." in off_text  # uncompressed keeps the whole chunk
    assert "Keep this answer sentence." in on_text
    assert "Drop this opening line." not in on_text  # the compressor pruned the off-query sentences
    assert len(on_text) < len(off_text)


def test_retrieve_does_not_compress_without_a_compressor(tmp_path):
    # A floor with no compressor loaded must leave chunks whole, never silently
    # fall back to the answer-dropping plain reranker.
    pack_dir = _build_pack(tmp_path)
    emb = StubEmbedder()
    res = retrieve([pack_dir], "the answer", SearchSettings(compress=0.5), SearchModels(emb),
                   emit=new_emitter().emit, trace_path=tmp_path / "c.json")
    assert "Drop this opening line." in res.packs[0].rows[0].text
