"""test_big_build.py (sprint 053): a build saves each document as it finishes.

Offline: a stub embedder and text files. The pool test runs real worker processes, one of
which is killed.
"""
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
from support.small_packs import use_unstemmed_index

import sagerag.indexing.workers as workers
from sagerag.indexing.build import BuildSettings, BuildTools, Profile, build_pack
from sagerag.inference.embedding import Embedder
from sagerag.packs.schema import connect
from sagerag.signals import assert_no_signal, assert_signal, new_emitter
from sagerag.vendor.sdd import SignalEmitter


class CountingEmbedder(Embedder):
    model = adapter = "stub"

    def __init__(self, stop_at: str | None = None) -> None:
        self.stop_at, self.texts = stop_at, []

    def __call__(self, texts):
        if self.stop_at and any(self.stop_at in t for t in texts):
            raise ConnectionError("down")
        self.texts += texts
        return [[float(len(t) % 7), float(sum(map(ord, t)) % 11), 1.0] for t in texts]


@pytest.fixture
def place(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    for name in ("alpha", "beta", "gamma"):
        (src / f"{name}.md").write_text(f"# {name}\n\nnotes on {name}word here.\n", encoding="utf-8")
    return src, tmp_path / "packs" / "p" / "pack.db"


ONE_WORKER = BuildSettings(workers=1)
PROSE = BuildSettings(profile=Profile.PROSE, workers=1)


def run(
    place: tuple[Path, Path], embedder: Embedder, settings: BuildSettings = ONE_WORKER
) -> tuple[int, SignalEmitter]:
    em = new_emitter()
    return build_pack("p", place[0], place[1], settings, BuildTools(embedder), em.emit), em


def found(db, word):
    conn = connect(db)
    try:
        return [r[0] for r in conn.execute(
            "SELECT s.rel_path FROM fts_chunks f JOIN chunks c ON c.id = f.rowid "
            "JOIN sources s ON s.id = c.source_id WHERE fts_chunks MATCH ?", (word,))]
    finally:
        conn.close()


def check_index(db):
    conn = connect(db)
    try:  # FTS5 compares its index with the rows it was made from, and raises if they differ
        conn.execute("INSERT INTO fts_chunks(fts_chunks, rank) VALUES ('integrity-check', 1)")
    finally:
        conn.close()


def test_a_stopped_build_goes_on_from_the_documents_it_saved(place):
    unfinished = place[1].with_name("pack.building.db")
    code, _ = run(place, CountingEmbedder(stop_at="gamma"))
    assert code == 1 and unfinished.exists() and not place[1].exists()

    again = CountingEmbedder()
    code, em = run(place, again)
    assert code == 0 and len(again.texts) == 1 and "gamma" in again.texts[0]
    assert_signal(em, "BUILD_COMPLETE", sources_built=1, sources_unchanged=2, chunk_count=3)
    assert not unfinished.exists() and json.loads(place[1].with_name("pack.json").read_text())["source_count"] == 3
    assert [found(place[1], f"{n}word") for n in ("alpha", "beta", "gamma")] == [["alpha.md"], ["beta.md"], ["gamma.md"]]
    check_index(place[1])


def test_an_unfinished_pack_built_with_other_settings_is_started_again(place):
    run(place, CountingEmbedder(stop_at="gamma"))
    embedder = CountingEmbedder()
    code, _ = run(place, embedder, PROSE)
    assert code == 0 and len(embedder.texts) == 3


def test_the_old_pack_is_whole_until_the_new_one_is(place):
    run(place, CountingEmbedder())
    code, _ = run(place, CountingEmbedder(stop_at="gamma"), PROSE)
    assert code == 1 and found(place[1], "gammaword") == ["gamma.md"]
    assert json.loads(place[1].with_name("pack.json").read_text())["chunking"]["profile"] == "technical"


def test_a_rebuilt_pack_leaves_the_one_before_it(place):
    run(place, CountingEmbedder())
    run(place, CountingEmbedder(), PROSE)
    before = place[1].with_name("pack.previous.db")
    assert found(before, "gammaword") == ["gamma.md"]
    assert json.loads(before.with_suffix(".json").read_text())["chunking"]["profile"] == "technical"


def test_the_keyword_index_follows_a_changed_and_a_removed_document(place):
    run(place, CountingEmbedder())
    (place[0] / "beta.md").write_text("# beta\n\nnow about deltaword.\n", encoding="utf-8")
    code, _ = run(place, CountingEmbedder(), BuildSettings(workers=1, leave_out=frozenset({"alpha.md"})))
    assert code == 0
    assert [found(place[1], w) for w in ("alphaword", "betaword", "deltaword")] == [[], [], ["beta.md"]]
    check_index(place[1])


def held(db: Path) -> tuple[list[tuple], list[tuple]]:
    """Every passage and every vector in the pack."""
    conn = connect(db)
    try:
        return (
            conn.execute("SELECT * FROM chunks ORDER BY id").fetchall(),
            conn.execute("SELECT rowid, embedding FROM vec_chunks ORDER BY rowid").fetchall(),
        )
    finally:
        conn.close()


def test_a_build_with_nothing_changed_gives_an_old_pack_a_stemmed_index(place: tuple[Path, Path]) -> None:
    run(place, CountingEmbedder())
    use_unstemmed_index(place[1])
    before = held(place[1])
    assert found(place[1], "note") == []  # the passages say "notes"
    again = CountingEmbedder()
    code, em = run(place, again)
    assert code == 0 and again.texts == []
    assert_no_signal(em, "SOURCE_READ")
    assert_signal(em, "BUILD_COMPLETE", sources_built=0, sources_unchanged=3, chunk_count=3)
    assert held(place[1]) == before
    assert sorted(found(place[1], "note")) == ["alpha.md", "beta.md", "gamma.md"]
    check_index(place[1])


def test_a_folder_without_text_makes_no_pack(place):
    for file in place[0].iterdir():
        file.write_text("", encoding="utf-8")
    code, em = run(place, CountingEmbedder())
    assert code == 1
    assert_signal(em, "BUILD_COMPLETE", exit_code=1)
    assert not place[1].exists() and not place[1].with_name("pack.building.db").exists()


def test_an_empty_document_read_first_is_kept(place):
    (place[0] / "a.md").write_text("", encoding="utf-8")
    code, em = run(place, CountingEmbedder())
    assert code == 0
    assert_signal(em, "PACK_WRITTEN", source_count=4)


class DiesOnBeta:
    def extract(self, path):
        if "beta" in str(path):
            os.kill(os.getpid(), signal.SIGKILL)
        from sagerag.ingestion.text import TextExtractor

        return TextExtractor().extract(path)


def _dying_worker(*_):
    workers._WORKER_CHOICE = lambda _: DiesOnBeta()


def test_a_document_that_kills_its_worker_is_skipped_and_the_rest_are_built(place, monkeypatch):
    monkeypatch.setattr(workers, "_worker_init", _dying_worker)
    code, em = run(place, CountingEmbedder(), BuildSettings(workers=3))
    assert code == 2
    assert_signal(em, "SOURCE_SKIPPED", rel_path="beta.md", reason="extractor_error")
    assert_signal(em, "BUILD_COMPLETE", sources_built=2, sources_skipped=1, chunk_count=2)


def test_workers_are_bounded_by_memory(monkeypatch):
    monkeypatch.setattr(workers.os, "cpu_count", lambda: 18)
    for gigabytes, count in ((8, 1), (16, 1), (64, 2), (128, 5), (512, 18)):
        monkeypatch.setattr(workers.os, "sysconf", lambda key, g=gigabytes: 4096 if key == "SC_PAGE_SIZE" else g * 2**18)
        assert workers.worker_count() == count


def test_workers_leave_when_the_build_is_killed(tmp_path):
    script = tmp_path / "hold.py"
    script.write_text(
        "import os, time\n"
        "from concurrent.futures import ProcessPoolExecutor\n"
        "from sagerag.indexing.workers import _worker_init\n"
        "if __name__ == '__main__':\n"
        "    pool = ProcessPoolExecutor(1, initializer=_worker_init, initargs=('docling', None, 700))\n"
        "    print(pool.submit(os.getpid).result(), flush=True)\n"
        "    time.sleep(60)\n")
    held = subprocess.Popen([sys.executable, str(script)], stdout=subprocess.PIPE, text=True,
                            env={**os.environ, "PYTHONPATH": str(Path(workers.__file__).parents[2])})
    worker = int(held.stdout.readline())
    held.kill()
    held.wait()
    for _ in range(100):
        try:
            os.kill(worker, 0)
        except ProcessLookupError:
            return
        time.sleep(0.1)
    os.kill(worker, signal.SIGKILL)
    pytest.fail("the worker outlived its build")
