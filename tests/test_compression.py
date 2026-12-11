"""Knowledge compression: Provence's method on the reranker StyleRAG ships.

Unit tests on prune_text, then one wiring test that a knowledge retrieve with a
compression floor prunes the returned chunk to its query-relevant sentences.
"""
import hashlib
import random

from stylerag.build import build_pack
from stylerag.compression import prune_text, split_sentences
from stylerag.retrieval import retrieve
from stylerag.signals import new_emitter

DIM = 768


class KeepWordReranker:
    """Scores a passage high when it contains 'keep', low otherwise -- a stand-in
    for the cross-encoder so pruning is hand-checkable."""

    model = "kw"
    adapter = "stub"

    def __call__(self, query, passages):
        return [5.0 if "keep" in p.lower() else -5.0 for p in passages]


class StubEmbedder:
    model = "stub"
    adapter = "stub"

    def __call__(self, texts):
        out = []
        for t in texts:
            seed = int.from_bytes(hashlib.sha256(t.encode("utf-8")).digest()[:8], "big")
            rng = random.Random(seed)
            out.append([rng.uniform(-1.0, 1.0) for _ in range(DIM)])
        return out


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


def _build_knowledge(tmp_path):
    src = tmp_path / "corpus"
    src.mkdir()
    (src / "doc.md").write_text(
        "# Doc\n\nDrop this opening line. Keep this answer sentence. Drop this trailing line.\n",
        encoding="utf-8",
    )
    pack = tmp_path / "packs" / "kn.knowledge" / "pack.db"
    build_pack(pack_name="kn", pack_type="knowledge", source_dir=src, pack_path=pack,
               emit=new_emitter().emit, embedder=StubEmbedder(), profile="prose")
    return pack.parent


def test_retrieve_compresses_knowledge_when_floor_set(tmp_path):
    pack_dir = _build_knowledge(tmp_path)
    rr = KeepWordReranker()
    emb = StubEmbedder()
    off = retrieve([pack_dir], "the answer", emit=new_emitter().emit, embedder=emb,
                   reranker=rr, trace_path=tmp_path / "a.json")
    on = retrieve([pack_dir], "the answer", emit=new_emitter().emit, embedder=emb,
                  reranker=rr, compress_min_score=0.0, trace_path=tmp_path / "b.json")
    off_text = off.packs[0].rows[0]["text"]
    on_text = on.packs[0].rows[0]["text"]
    assert "Drop this opening line." in off_text  # uncompressed keeps the whole chunk
    assert "Keep this answer sentence." in on_text
    assert "Drop this opening line." not in on_text  # compression pruned the off-query sentences
    assert len(on_text) < len(off_text)
