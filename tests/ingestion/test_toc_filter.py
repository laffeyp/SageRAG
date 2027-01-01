"""Table-of-contents pages must not be indexed as answer chunks.

A TOC page extracts as dot-leader runs before page numbers and, indexed as a
chunk, ranks as an answer because it names the topic -- the wart seen on the
sw-arch pack, where a Release It! contents page ranked first for a circuit-
breaker query. The build drops such pages. Two checks: the detector flags the
real TOC text and spares prose, and a built pack excludes the TOC page.
"""
import hashlib
import random

from sagerag.indexing.build import BuildSettings, BuildTools, Profile, build_pack
from sagerag.inference.embedding import Embedder
from sagerag.ingestion.titles import is_toc_like
from sagerag.packs.schema import connect
from sagerag.signals import new_emitter

DIM = 768

# The actual rank-1 chunk observed on sw-arch (Release It!, p.6), verbatim slice.
REAL_TOC = (
    "61 4.3 Cascading Failures . . . . . . . . . . . . . . . . . . . 65 4.4 Users "
    ". . . . . . . . . . . . . . . . . . . . . . . 106 Stability Patterns 110 5.1 "
    "Use Timeouts . . . . . . . . . . . . . . . . . . 111 5.2 Circuit Breaker "
    ". . . . . . . . . . . . . . . . . 115 5.3 Bulkheads . . . . . . . . . . . 119"
)
PROSE = (
    "The circuit breaker pattern stops calling a failing service after repeated "
    "errors. It trips open, waits, then tries again. This is a stability pattern."
)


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


def test_detector_flags_the_real_toc_and_spares_prose():
    assert is_toc_like(REAL_TOC) is True       # the chunk that ranked first on sw-arch
    assert is_toc_like(PROSE) is False          # a real answer paragraph
    assert is_toc_like("See section 3.2. Then read the rest.") is False  # a period or two, not leaders


def test_built_pack_excludes_the_toc_page(tmp_path):
    src = tmp_path / "corpus"
    src.mkdir()
    (src / "book.md").write_text(
        f"# Contents\n\n{REAL_TOC}\n\n# Stability Patterns\n\n{PROSE}\n", encoding="utf-8"
    )
    pack = tmp_path / "packs" / "book" / "pack.db"
    settings = BuildSettings(profile=Profile.TECHNICAL)
    code = build_pack("book", src, pack, settings, BuildTools(StubEmbedder()), new_emitter().emit)
    assert code == 0
    conn = connect(pack)
    try:
        texts = [r[0] for r in conn.execute("SELECT text FROM chunks")]
    finally:
        conn.close()
    assert any("circuit breaker pattern" in t.lower() for t in texts)  # the prose is indexed
    assert not any(is_toc_like(t) for t in texts)                      # the TOC page is not
