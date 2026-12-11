"""The style pack serves a voice, not an answer.

Build a style pack from two short prose files with a stub embedder, then check:
the author's description lands in profile.md and the served block; retrieval
returns a representative sample that does not change with the query (voice is
topic-independent); and the style path neither embeds the query nor fuses.
"""
import hashlib
import random

from stylerag.build import build_pack
from stylerag.retrieval import retrieve
from stylerag.signals import assert_no_signal, assert_signal, new_emitter

DIM = 768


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


stub = StubEmbedder()


def _corpus(tmp_path):
    src = tmp_path / "corpus"
    src.mkdir()
    (src / "a.md").write_text(
        "The cat sat. It was small and quiet. The sun rose over the low hill.\n",
        encoding="utf-8",
    )
    (src / "b.md").write_text(
        "He walked on. The road ran long, although the day was short. She waited at the gate.\n",
        encoding="utf-8",
    )
    return src


def _build(tmp_path, description):
    pack = tmp_path / "packs" / "voice.style" / "pack.db"
    em = new_emitter()
    code = build_pack(
        pack_name="voice", pack_type="style", source_dir=_corpus(tmp_path),
        pack_path=pack, emit=em.emit, embedder=stub, profile="prose",
        description=description,
    )
    return pack, em, code


def test_build_writes_the_description_as_the_voice_note(tmp_path):
    pack, em, code = _build(tmp_path, "Plain, short, concrete. Anglo-Saxon diction.")
    assert code == 0
    prof = pack.parent / "profile.md"
    assert prof.is_file()
    assert "Plain, short, concrete" in prof.read_text(encoding="utf-8")
    assert_signal(em, "PROFILE_WRITTEN", pack_name="voice")


def test_no_description_writes_no_profile(tmp_path):
    pack, em, code = _build(tmp_path, None)
    assert code == 0
    assert not (pack.parent / "profile.md").exists()
    assert_no_signal(em, "PROFILE_WRITTEN")


def test_style_retrieve_is_query_independent_and_does_not_fuse(tmp_path):
    pack, _, _ = _build(tmp_path, "A voice note.")
    em = new_emitter()
    r1 = retrieve([pack.parent], "cats and sunrises", emit=em.emit, embedder=stub,
                  trace_path=tmp_path / "t1.json")
    r2 = retrieve([pack.parent], "a completely unrelated question", emit=em.emit,
                  embedder=stub, trace_path=tmp_path / "t2.json")
    ids1 = [row["id"] for row in r1.packs[0].rows]
    ids2 = [row["id"] for row in r2.packs[0].rows]
    assert ids1 and ids1 == ids2
    assert r1.packs[0].block_kind == "STYLE_CONTEXT"
    assert "STYLE_CONTEXT" in r1.blocks[0]
    assert "A voice note." in r1.blocks[0]
    assert "Examples:" in r1.blocks[0]
    # The voice path ranks nothing by the query: no embed, no fusion.
    assert_no_signal(em, "QUERY_EMBEDDED")
    assert_no_signal(em, "RESULTS_FUSED")
    assert_signal(em, "CONTEXT_BLOCK_BUILT", pack_type="style", block_kind="STYLE_CONTEXT")
