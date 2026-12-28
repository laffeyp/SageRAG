"""End-to-end test of the real CLI (`python -m sagerag`) by subprocess.

The build test needs a live Ollama with embeddinggemma-2:latest; it skips otherwise.
"""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import urllib.request
from pathlib import Path

import pytest

from sagerag.cli import resolve_embedder
from sagerag.embedding import OllamaEmbedder, SentenceTransformerEmbedder

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures" / "knowledge"
MODEL = "embeddinggemma-2:latest"


def _cli(cwd, *args):
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    return subprocess.run(
        [sys.executable, "-m", "sagerag", *args],
        cwd=cwd, env=env, capture_output=True, text=True, timeout=600,
    )


def _require_ollama():
    try:
        with urllib.request.urlopen("http://localhost:11434/api/tags", timeout=3) as resp:
            names = [m["name"] for m in json.loads(resp.read())["models"]]
    except Exception as exc:
        pytest.skip(f"Ollama unreachable: {exc}")
    if MODEL not in names:
        pytest.skip(f"{MODEL} not pulled in Ollama")


def test_add_writes_registry_entry(tmp_path):
    src = tmp_path / "src"
    shutil.copytree(FIXTURES, src)
    trace = tmp_path / "add.jsonl"
    r = _cli(tmp_path, "add", str(src), "--name", "demo", "--signals-out", str(trace))
    assert r.returncode == 0, r.stderr
    reg = json.loads((tmp_path / "registry.json").read_text())
    assert reg == {"demo": {"dir": str(src.resolve()), "profile": "technical"}}
    lines = [json.loads(l) for l in trace.read_text().splitlines()]
    assert [l["tag"] for l in lines] == ["SOURCE_REGISTERED"]
    assert lines[0]["name"] == "demo"


def test_add_missing_dir_exits_1(tmp_path):
    r = _cli(tmp_path, "add", str(tmp_path / "nope"), "--name", "x")
    assert r.returncode == 1
    assert not (tmp_path / "registry.json").exists()


def test_build_unknown_name_exits_1(tmp_path):
    r = _cli(tmp_path, "build", "ghost", "--embed", f"ollama:{MODEL}")
    assert r.returncode == 1


def test_embed_parser_ollama_splits_on_first_colon():
    e = resolve_embedder("ollama:embeddinggemma-2:latest")
    assert isinstance(e, OllamaEmbedder)
    assert e.model == "embeddinggemma-2:latest"


def test_embed_parser_st_returns_sentence_transformer(monkeypatch):
    import sagerag.cli as cli

    seen = {}

    class Fake:
        def __init__(self, model):
            seen["model"] = model

    monkeypatch.setattr(cli, "SentenceTransformerEmbedder", Fake)
    assert isinstance(cli.resolve_embedder("st:org/X"), Fake)
    assert seen["model"] == "org/X"
    assert SentenceTransformerEmbedder.adapter == "sentence-transformers"


def test_embed_parser_rejects_bad_spec():
    for bad in ("ollama", "ollama:", "foo:bar"):
        with pytest.raises(ValueError):
            resolve_embedder(bad)


def test_real_cli_build_against_ollama(tmp_path):
    _require_ollama()
    src = tmp_path / "src"
    shutil.copytree(FIXTURES, src)
    assert _cli(tmp_path, "add", str(src), "--name", "demo").returncode == 0

    trace = tmp_path / "trace.jsonl"
    r = _cli(tmp_path, "build", "demo", "--embed", f"ollama:{MODEL}", "--signals-out", str(trace))
    skipped = sum(1 for p in src.rglob("*") if p.is_file() and b"\x00" in p.read_bytes()[:1024])
    assert r.returncode == (2 if skipped else 0), r.stderr

    pack_dir = tmp_path / "packs" / "demo"
    assert (pack_dir / "pack.db").exists()
    meta = json.loads((pack_dir / "pack.json").read_text())
    assert meta["embedding"]["model"] == MODEL
    assert meta["embedding"]["adapter"] == "ollama"
    dim = meta["embedding"]["dim"]
    assert isinstance(dim, int) and dim > 0

    import sqlite_vec
    conn = sqlite3.connect(pack_dir / "pack.db")
    conn.enable_load_extension(True)
    sqlite_vec.load(conn)
    conn.enable_load_extension(False)
    n_chunks = conn.execute("SELECT count(*) FROM chunks").fetchone()[0]
    n_vecs = conn.execute("SELECT count(*) FROM vec_chunks").fetchone()[0]
    conn.close()
    assert n_chunks > 0 and n_vecs == n_chunks == meta["chunk_count"]

    lines = [json.loads(l) for l in trace.read_text().splitlines()]
    assert lines[0]["tag"] == "BUILD_STARTED"
    assert lines[-1]["tag"] == "BUILD_COMPLETE"
    assert lines[-1]["exit_code"] == r.returncode
    assert any(
        l["tag"] == "EMBED_BATCH_REQUESTED" and l["model"] == MODEL for l in lines
    )


# --- sprint 014: `packs` and `inspect last` (read-only, deterministic, no network) ---


class _StubEmbedder:
    model = "stub"
    adapter = "stub"

    def __call__(self, texts):
        import hashlib
        import random

        out = []
        for t in texts:
            seed = int.from_bytes(hashlib.sha256(t.encode("utf-8")).digest()[:8], "big")
            rng = random.Random(seed)
            out.append([rng.uniform(-1.0, 1.0) for _ in range(16)])
        return out


def _tags(path):
    return [json.loads(l) for l in Path(path).read_text().splitlines()]


def _built_workspace(tmp_path, monkeypatch, names=("alpha", "beta")):
    import sagerag.cli as cli

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, "resolve_embedder", lambda spec: _StubEmbedder())
    for n in names:
        src = tmp_path / f"src_{n}"
        shutil.copytree(FIXTURES, src)
        assert cli.main(["add", str(src), "--name", n]) == 0
    code = cli.main(["build", "--embed", "ollama:stub"])
    assert code in (0, 2)
    return cli


def test_packs_lists_built_and_excludes_unbuilt(tmp_path, monkeypatch, capsys):
    cli = _built_workspace(tmp_path, monkeypatch)
    src = tmp_path / "src_gamma"
    shutil.copytree(FIXTURES, src)
    assert cli.main(["add", str(src), "--name", "gamma"]) == 0  # registered, not built
    capsys.readouterr()
    sink = tmp_path / "packs.jsonl"
    assert cli.main(["packs", "--signals-out", str(sink)]) == 0
    out = capsys.readouterr().out
    for n in ("alpha", "beta"):
        line = next(l for l in out.splitlines() if l.startswith(n))
        meta = json.loads((tmp_path / "packs" / n / "pack.json").read_text())
        assert f"{meta['chunk_count']} chunks" in line
        assert meta["built_at"] in line
    gamma = next(l for l in out.splitlines() if l.startswith("gamma"))
    assert "not built" in gamma
    lines = _tags(sink)
    assert [l["tag"] for l in lines] == ["PACKS_LISTED"]
    assert lines[0]["pack_count"] == 2


def test_label_is_recorded_and_shown_and_changes_nothing_else(tmp_path, monkeypatch, capsys):
    cli = _built_workspace(tmp_path, monkeypatch, names=("plain",))
    src = tmp_path / "src_plain"
    assert cli.main(["add", str(src), "--name", "noted", "--for", "voice"]) == 0
    sink = tmp_path / "build.jsonl"
    assert cli.main(["build", "noted", "--signals-out", str(sink)]) in (0, 2)
    assert json.loads((tmp_path / "registry.json").read_text())["noted"]["label"] == "voice"
    plain, noted = (json.loads((tmp_path / "packs" / n / "pack.json").read_text()) for n in ("plain", "noted"))
    assert noted["label"] == "voice" and "label" not in plain and "type" not in noted
    assert plain["chunk_count"] == noted["chunk_count"] and plain["chunking"] == noted["chunking"]
    assert _tags(sink)[0]["label"] == "voice"
    capsys.readouterr()
    cli.main(["packs"])
    lines = capsys.readouterr().out.splitlines()
    assert next(l for l in lines if l.startswith("noted")).endswith("\tvoice")


@pytest.mark.parametrize("suffix", ["knowledge", "style"])
def test_pack_built_under_the_old_layout_is_found_and_updated_in_place(tmp_path, monkeypatch, capsys, suffix):
    cli = _built_workspace(tmp_path, monkeypatch, names=("old",))
    (tmp_path / "packs" / "old").rename(tmp_path / "packs" / f"old.{suffix}")
    reg = json.loads((tmp_path / "registry.json").read_text())
    reg["old"]["type"] = suffix  # what an older `add` wrote
    (tmp_path / "registry.json").write_text(json.dumps(reg), encoding="utf-8")
    capsys.readouterr()
    assert cli.main(["packs"]) == 0
    assert " chunks\tbuilt " in capsys.readouterr().out
    sink = tmp_path / "again.jsonl"
    assert cli.main(["build", "old", "--signals-out", str(sink)]) in (0, 2)
    assert not (tmp_path / "packs" / "old").exists()
    tags = [l["tag"] for l in _tags(sink)]
    assert "SOURCE_UNCHANGED" in tags and "SOURCE_CHUNKED" not in tags


def test_packs_empty_registry(tmp_path, monkeypatch, capsys):
    import sagerag.cli as cli

    monkeypatch.chdir(tmp_path)
    sink = tmp_path / "packs.jsonl"
    assert cli.main(["packs", "--signals-out", str(sink)]) == 0
    assert "no packs" in capsys.readouterr().out
    lines = _tags(sink)
    assert [l["tag"] for l in lines] == ["PACKS_LISTED"]
    assert lines[0]["pack_count"] == 0


def test_inspect_last_absent_then_present(tmp_path, monkeypatch, capsys):
    cli = _built_workspace(tmp_path, monkeypatch, names=("alpha",))
    capsys.readouterr()
    sink = tmp_path / "inspect1.jsonl"
    assert cli.main(["inspect", "last", "--signals-out", str(sink)]) == 0
    assert "no retrieve has run yet" in capsys.readouterr().out
    lines = _tags(sink)
    assert [l["tag"] for l in lines] == ["TRACE_READ"]
    assert lines[0]["found"] is False

    from sagerag.retrieval import retrieve
    from sagerag.signals import new_emitter

    em = new_emitter()
    retrieve(
        [tmp_path / "packs" / "alpha"], "event storage",
        emit=em.emit, embedder=_StubEmbedder(),
    )
    trace = json.loads((tmp_path / "last_trace.json").read_text())
    returned = trace["packs"][0]["returned"]
    assert returned

    sink2 = tmp_path / "inspect2.jsonl"
    assert cli.main(["inspect", "last", "--signals-out", str(sink2)]) == 0
    out = capsys.readouterr().out
    assert "alpha" in out and "dense:" in out and "keyword:" in out and "fused:" in out
    assert "returned: " + ", ".join(str(i) for i in returned) in out
    lines = _tags(sink2)
    assert [l["tag"] for l in lines] == ["TRACE_READ"]
    assert lines[0]["found"] is True
