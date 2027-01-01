"""A pack keeps the pictures its databases point to, and loses the numbered ones none does.

Offline: a stub embedder and a stub extractor that gives each document as many figures as its
text asks for, each with bytes that tell which document and which version it came from.
"""
from pathlib import Path

import pytest

from sagerag.document import ExtractResult, Figure
from sagerag.indexing.build import BuildSettings, BuildTools, Profile, build_pack
from sagerag.inference.embedding import Embedder
from sagerag.packs.schema import connect
from sagerag.packs.store import delete_stray_pictures, remove_source
from sagerag.signals import new_emitter

TECHNICAL = BuildSettings(workers=1)
PROSE = BuildSettings(profile=Profile.PROSE, workers=1)
DATABASES = ("pack.db", "pack.previous.db", "pack.building.db")


class StubEmbedder(Embedder):
    model = adapter = "stub"

    def __init__(self, stop_at: str | None = None) -> None:
        self.stop_at = stop_at

    def __call__(self, texts):
        if self.stop_at and any(self.stop_at in t for t in texts):
            raise ConnectionError("down")
        return [[float(len(t) % 7), 1.0, 0.0] for t in texts]


class FigureExtractor:
    """A file reads `<how many figures> <words>`."""

    engine = "stubfig"

    def extract(self, path):
        text = path.read_text(encoding="utf-8")
        count = int(text.split()[0])
        figures = [Figure(f"{path.name} {i} {text}".encode(), i + 1, "{}", "a figure") for i in range(count)]
        return ExtractResult(f"# {path.stem}\n\nnotes on {path.stem}: {text}\n", 2, 0, count, self.engine, figures)


@pytest.fixture
def place(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    for name, count in (("alpha", 2), ("beta", 1), ("gamma", 2)):
        (src / f"{name}.md").write_text(f"{count} first", encoding="utf-8")
    return src, tmp_path / "packs" / "p" / "pack.db"


def build(place, settings=TECHNICAL, stop_at=None):
    tools = BuildTools(StubEmbedder(stop_at), FigureExtractor())
    return build_pack("p", place[0], place[1], settings, tools, new_emitter().emit)


def on_disk(place) -> set[str]:
    return {p.name for p in (place[1].parent / "figures").iterdir()}


def held(db: Path) -> dict[str, str]:
    """{picture file name: rel_path of the document it belongs to}, as `db` says."""
    conn = connect(db)
    try:
        rows = conn.execute(
            "SELECT f.image_path, s.rel_path FROM figures f JOIN sources s ON s.id = f.source_id"
        ).fetchall()
    finally:
        conn.close()
    return {Path(image_path).name: rel_path for image_path, rel_path in rows}


def plant(place, name: str) -> Path:
    path = place[1].parent / "figures" / name
    path.write_bytes(b"left over")
    return path


def test_a_document_built_again_leaves_no_stray(place):
    assert build(place) == 0
    first = held(place[1])
    (place[0] / "alpha.md").write_text("1 second", encoding="utf-8")
    assert build(place) == 0
    now = held(place[1])
    assert on_disk(place) == set(now) and len(now) == 4
    assert {n for n, doc in first.items() if doc != "alpha.md"} < set(now)
    for name, doc in now.items():
        assert (place[1].parent / "figures" / name).read_bytes().startswith(doc.encode())


def test_a_stopped_build_deletes_nothing_and_the_next_leaves_no_stray(place):
    (place[1].parent / "figures").mkdir(parents=True)
    planted = plant(place, "40.png")
    assert build(place, stop_at="gamma") == 1
    stopped = on_disk(place)
    assert planted.name in stopped and len(stopped) == 6  # the planted one and 5 written, gamma's 2 unsaved
    assert build(place) == 0
    assert on_disk(place) == set(held(place[1])) and len(on_disk(place)) == 5


def test_a_failed_build_in_place_deletes_nothing(place):
    assert build(place) == 0
    plant(place, "40.png")
    before = on_disk(place)
    (place[0] / "alpha.md").write_text("1 second", encoding="utf-8")
    assert build(place, stop_at="second") == 1
    assert before < on_disk(place)


def test_a_rebuild_keeps_the_previous_packs_pictures_and_the_next_clears_them(place):
    previous = place[1].with_name("pack.previous.db")
    assert build(place) == 0
    first = set(held(place[1]))
    assert build(place, PROSE) == 0
    second = set(held(place[1]))
    assert set(held(previous)) == first and on_disk(place) == first | second and not first & second
    assert build(place) == 0
    third = set(held(place[1]))
    assert set(held(previous)) == second and on_disk(place) == second | third and not first & on_disk(place)


def test_an_unfinished_rebuild_keeps_its_pictures(place):
    assert build(place) == 0
    assert build(place, PROSE, stop_at="gamma") == 1
    unfinished = set(held(place[1].with_name("pack.building.db")))
    assert unfinished and remove_source(place[1], "gamma.md", new_emitter().emit) == 0
    delete_stray_pictures(place[1].parent)
    assert on_disk(place) == unfinished | set(held(place[1]))


def test_a_removed_documents_pictures_go_with_the_next_build_and_no_others(place):
    assert build(place) == 0
    before = held(place[1])
    assert remove_source(place[1], "alpha.md", new_emitter().emit) == 0
    assert on_disk(place) == set(before)  # a build may be under way, so a removal deletes none
    assert build(place, BuildSettings(workers=1, leave_out=frozenset({"alpha.md"}))) == 0
    assert on_disk(place) == {name for name, doc in before.items() if doc != "alpha.md"} and len(on_disk(place)) == 3


@pytest.mark.parametrize("database", DATABASES)
@pytest.mark.parametrize("content", [b"this is no database " * 100, b""], ids=["garbage", "empty"])
def test_an_unreadable_database_means_nothing_is_deleted(place, database, content):
    assert build(place) == 0
    plant(place, "40.png")
    before = on_disk(place)
    place[1].with_name(database).write_bytes(content)
    delete_stray_pictures(place[1].parent)
    assert on_disk(place) == before


def test_a_finished_build_beside_an_unreadable_database_deletes_nothing(place):
    assert build(place) == 0
    first = set(held(place[1]))
    place[1].with_name("pack.previous.db").write_bytes(b"this is no database " * 100)
    (place[0] / "alpha.md").write_text("1 second", encoding="utf-8")
    assert build(place) == 0
    assert first < on_disk(place)


def test_a_folder_without_a_pack_db_keeps_every_file(place):
    assert build(place) == 0
    before = on_disk(place)
    place[1].unlink()
    delete_stray_pictures(place[1].parent)
    assert on_disk(place) == before


def test_only_numbered_pictures_in_the_packs_own_figures_are_deleted(place, tmp_path):
    assert build(place) == 0
    figures = place[1].parent / "figures"
    others = {"cover.png", "a40.png", "40.jpg", "41.PNG", "40.png.bak", "-4.png", "notes.txt"}
    for name in others:
        plant(place, name)
    (figures / "42.png").mkdir()
    elsewhere = tmp_path / "43.png"
    elsewhere.write_bytes(b"someone's")
    (figures / "43.png").symlink_to(elsewhere)
    beside = place[1].parent / "44.png"
    beside.write_bytes(b"outside figures")
    stray = plant(place, "45.png")
    kept = set(held(place[1]))
    delete_stray_pictures(place[1].parent)
    assert not stray.exists()
    assert on_disk(place) == kept | others | {"42.png", "43.png"}
    assert elsewhere.exists() and beside.exists()
    assert sorted(p.name for p in place[0].iterdir()) == ["alpha.md", "beta.md", "gamma.md"]


def test_a_figures_folder_that_is_a_link_is_left_alone(place, tmp_path):
    assert build(place) == 0
    figures, elsewhere = place[1].parent / "figures", tmp_path / "pictures"
    figures.rename(elsewhere)
    figures.symlink_to(elsewhere)
    stray = plant(place, "40.png")
    delete_stray_pictures(place[1].parent)
    assert stray.exists()
