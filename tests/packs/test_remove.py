"""test_remove.py (sprint 028): `sagerag remove` drops one document from a
built pack and `add` works at document grain. Deterministic: a stub embedder
builds a two-document pack, no backend.
"""
import argparse
import hashlib
import json
import random

from sagerag import cli
from sagerag.cli import commands, repl
from sagerag.indexing.build import build_pack
from sagerag.packs.schema import connect
from sagerag.signals import new_emitter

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


def _counts(pack_db):
    conn = connect(pack_db)
    try:
        by_doc = {
            rp: n for rp, n in conn.execute(
                "SELECT s.rel_path, COUNT(*) FROM chunks c JOIN sources s ON c.source_id = s.id "
                "GROUP BY s.rel_path"
            )
        }
        vec = conn.execute("SELECT COUNT(*) FROM vec_chunks").fetchone()[0]
    finally:
        conn.close()
    return by_doc, vec


def _fts_hits(pack_db, term):
    conn = connect(pack_db)
    try:
        return conn.execute("SELECT COUNT(*) FROM fts_chunks WHERE fts_chunks MATCH ?", (term,)).fetchone()[0]
    finally:
        conn.close()


def _build_two_doc(tmp):
    src = tmp / "corpora" / "demo"
    src.mkdir(parents=True)
    (src / "a.md").write_text("# A\n\nalpha text about replication of data.\n", encoding="utf-8")
    (src / "b.md").write_text("# B\n\nbeta text about indexing of keywords.\n", encoding="utf-8")
    pack_db = tmp / "packs" / "demo" / "pack.db"
    code = build_pack(
        pack_name="demo", source_dir=src, pack_path=pack_db,
        emit=new_emitter().emit, embedder=StubEmbedder(), profile="prose",
    )
    assert code in (0, 2)
    return src, pack_db


def _registry(tmp, src):
    (tmp / "registry.json").write_text(
        json.dumps({"demo": {"dir": str(src), "profile": "prose"}}),
        encoding="utf-8",
    )


def test_remove_drops_one_document(tmp_path, monkeypatch):
    src, pack_db = _build_two_doc(tmp_path)
    _registry(tmp_path, src)
    monkeypatch.chdir(tmp_path)
    before, before_vec = _counts(pack_db)
    assert "a.md" in before and "b.md" in before
    assert _fts_hits(pack_db, "replication") >= 1

    trace = tmp_path / "rm.jsonl"
    code = commands._cmd_remove(argparse.Namespace(pack="demo", doc="a.md", yes=True, signals_out=str(trace)))
    assert code == 0

    after, after_vec = _counts(pack_db)
    assert "a.md" not in after                       # a.md's chunks gone
    assert after.get("b.md") == before["b.md"]       # b.md untouched
    assert after_vec == before_vec - before["a.md"]  # exactly a.md's vectors gone
    assert _fts_hits(pack_db, "replication") == 0    # FTS rebuilt: a.md's word gone
    assert _fts_hits(pack_db, "indexing") >= 1       # b.md's word still found
    assert (src / "a.md").exists()                   # the user's own file is not touched
    assert (src / "b.md").exists()
    tags = [json.loads(line)["tag"] for line in trace.read_text().splitlines()]
    assert "SOURCE_REMOVED" in tags


def test_a_removed_document_stays_out_until_it_is_added_again(tmp_path, monkeypatch):
    src, pack_db = _build_two_doc(tmp_path)
    _registry(tmp_path, src)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(commands, "resolve_embedder", lambda spec: StubEmbedder())
    assert cli.main(["remove", "demo", "a.md", "--yes"]) == 0
    assert cli.main(["build", "demo"]) == 0
    assert set(_counts(pack_db)[0]) == {"b.md"} and (src / "a.md").exists()
    assert cli.main(["add", str(src), "--name", "demo"]) == 0
    assert cli.main(["build", "demo"]) == 0
    assert set(_counts(pack_db)[0]) == {"a.md", "b.md"}


def test_remove_asks_first(tmp_path, monkeypatch, capsys):
    src, pack_db = _build_two_doc(tmp_path)
    _registry(tmp_path, src)
    monkeypatch.chdir(tmp_path)
    before = _counts(pack_db)
    monkeypatch.setattr(commands.sys.stdin, "isatty", lambda: False, raising=False)
    assert cli.main(["remove", "demo", "a.md"]) == 1 and _counts(pack_db) == before
    monkeypatch.setattr(commands.sys.stdin, "isatty", lambda: True, raising=False)
    monkeypatch.setattr("builtins.input", lambda prompt: "")
    assert cli.main(["remove", "demo", "a.md"]) == 0 and _counts(pack_db) == before
    monkeypatch.setattr("builtins.input", lambda prompt: "y")
    assert cli.main(["remove", "demo", "a.md"]) == 0 and set(_counts(pack_db)[0]) == {"b.md"}


def test_an_emptied_folder_leaves_the_pack_as_it_was(tmp_path, monkeypatch, capsys):
    src, _ = _build_two_doc(tmp_path)
    _registry(tmp_path, src)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(commands, "resolve_embedder", lambda spec: StubEmbedder())
    before = _counts(tmp_path / "packs/demo/pack.db")
    for f in src.iterdir():
        f.rename(tmp_path / f.name)
    assert cli.main(["build", "demo"]) == 0
    assert _counts(tmp_path / "packs/demo/pack.db") == before
    assert "2 no longer in" in capsys.readouterr().err


def test_a_pack_is_not_pointed_at_another_folder(tmp_path, monkeypatch):
    src, _ = _build_two_doc(tmp_path)
    _registry(tmp_path, src)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "other").mkdir()
    assert cli.main(["add", str(tmp_path / "other"), "--name", "demo"]) == 1
    assert json.loads((tmp_path / "registry.json").read_text())["demo"]["dir"] == str(src)


def test_remove_unknown_document_returns_1_and_changes_nothing(tmp_path, monkeypatch):
    src, pack_db = _build_two_doc(tmp_path)
    _registry(tmp_path, src)
    monkeypatch.chdir(tmp_path)
    before, before_vec = _counts(pack_db)
    code = commands._cmd_remove(argparse.Namespace(pack="demo", doc="nope.md", signals_out=None))
    assert code == 1
    after, after_vec = _counts(pack_db)
    assert after == before and after_vec == before_vec


def test_query_prints_cited_block(tmp_path, monkeypatch, capsys):
    src, pack_db = _build_two_doc(tmp_path)
    _registry(tmp_path, src)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(commands, "default_embedder", lambda: StubEmbedder())
    import sagerag.inference.reranking as rr
    monkeypatch.setattr(rr, "default_reranker", lambda: (_ for _ in ()).throw(ImportError("no torch")))
    code = commands._cmd_query(argparse.Namespace(pack="demo", question="replication", signals_out=None))
    out = capsys.readouterr().out
    assert code == 0
    assert "Commentary (pack: demo)" in out   # the pack answered, cited, no model


def test_query_top_sets_the_number_of_passages(tmp_path, monkeypatch, capsys):
    src, _ = _build_two_doc(tmp_path)
    _registry(tmp_path, src)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(commands, "_load_search", lambda: (StubEmbedder(), None, None))
    monkeypatch.setattr(repl, "_load_search", lambda: (StubEmbedder(), None, None))
    assert cli.main(["query", "demo", "text"]) == 0
    assert "[2] " in capsys.readouterr().out
    assert cli.main(["query", "demo", "text", "--top", "1"]) == 0
    assert "[2] " not in capsys.readouterr().out


def test_query_unknown_pack_returns_1(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "registry.json").write_text("{}", encoding="utf-8")
    assert commands._cmd_query(argparse.Namespace(pack="nope", question="x", signals_out=None)) == 1


def test_add_file_is_document_grain(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    doc = tmp_path / "essay.md"
    doc.write_text("# Essay\n\nsome prose here.\n", encoding="utf-8")
    code = commands._cmd_add(argparse.Namespace(
        dir=str(doc), name="p", profile="prose", signals_out=None))
    assert code == 0
    reg = json.loads((tmp_path / "registry.json").read_text())
    assert reg["p"]["dir"] == str((tmp_path / "corpora" / "p").resolve())
    assert (tmp_path / "corpora" / "p" / "essay.md").is_file()  # the document was copied in
