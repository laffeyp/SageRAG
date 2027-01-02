"""Small packs whose vectors are fixed by a word in the text, so ranks can be worked out by hand."""
from pathlib import Path

from sagerag.indexing.build import BuildSettings, BuildTools, build_pack
from sagerag.inference.embedding import Embedder
from sagerag.packs.schema import connect
from sagerag.signals import new_emitter

QUERY = "storage beta"
MARKERS = {"alpha": [1, 0, 0, 0], "beta": [0, 1, 0, 0], "gamma": [0, 0, 1, 0], "delta": [0, 0, 0, 1]}
Q_VEC = [0.3, 1.0, 0.2, 0.0]


class StubEmbedder(Embedder):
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


def write_files(dirpath, files):
    dirpath.mkdir(parents=True, exist_ok=True)
    for name, body in files.items():
        (dirpath / name).write_text(body, encoding="utf-8")
    return dirpath


def use_unstemmed_index(db: Path) -> None:
    """Give a pack the keyword index of one built before words were stemmed."""
    conn = connect(db)
    conn.executescript(
        "DROP TABLE fts_chunks;"
        "CREATE VIRTUAL TABLE fts_chunks USING fts5(title, text, content='chunks', content_rowid='id');"
        "INSERT INTO fts_chunks(fts_chunks) VALUES ('rebuild');"
    )
    conn.close()


def build_small_pack(tmp, name, files, embedder):
    src = write_files(tmp / f"src-{name}", files)
    pack_dir = tmp / "packs" / name
    settings = BuildSettings(workers=1)  # in file order, so the ids below hold
    code = build_pack(name, src, pack_dir / "pack.db", settings, BuildTools(embedder), new_emitter().emit)
    assert code == 0
    return pack_dir


NOTES_FILES = {
    "a.md": "# Alpha\n\nalpha notes on storage.\n",
    "b.md": "# Beta\n\nbeta notes on storage engines and storage layout.\n",
    "c.md": "# Gamma\n\ngamma notes on indexing.\n",
    "d.md": "# Delta\n\ndelta notes unrelated.\n",
}
