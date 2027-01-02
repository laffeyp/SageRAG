"""PackStore: a pack saved, read back, changed and searched. Vectors are written by hand."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from support.small_packs import use_unstemmed_index

from sagerag.document import Figure, Passage, PassageKind
from sagerag.packs.registry import PACK_DB, PACK_JSON, PackInfo
from sagerag.packs.schema import MetaKey, connect
from sagerag.packs.store import (
    Candidate,
    Document,
    FoundPassage,
    IndexedSource,
    PackCounts,
    PackStore,
    PageUnit,
    StoredSource,
    open_page,
    remove_source,
)
from sagerag.signals import assert_signal, new_emitter

DIM = 3


def otters() -> IndexedSource:
    """Two pages; the second passage is the caption of the one figure."""
    figure = Figure(b"", 2, "{}", "a holt", image_path="figures/1.png")
    return IndexedSource(
        path="/books/otters.pdf",
        rel_path="otters.pdf",
        content_hash="h1",
        pages=[(1, "Otters swim."), (2, "A holt.")],
        passages=[
            Passage("Otters swim.", ("Life", "Water"), 1),
            Passage("a holt", ("Life",), 2, PassageKind.FIGURE_CAPTION, figure=figure),
        ],
        titles=["otters > Life > Water", "otters > Life"],
        vectors=[[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]],
        figures=[figure],
    )


def badgers(text: str = "Badgers dig.", content_hash: str = "h2") -> IndexedSource:
    """A source without pages: one numbered part."""
    return IndexedSource(
        path="/books/badgers.md",
        rel_path="badgers.md",
        content_hash=content_hash,
        pages=[(1, text)],
        passages=[Passage(text, part=1)],
        titles=["badgers"],
        vectors=[[0.0, 0.0, 1.0]],
        figures=[],
    )


@pytest.fixture
def db(tmp_path: Path) -> Path:
    path = tmp_path / "p" / PACK_DB
    with PackStore.create(path, DIM, "recipe-1") as store:
        store.save(otters())
        store.save(badgers())
    return path


def check_keyword_index(db: Path) -> None:
    conn = connect(db)
    try:  # FTS5 compares its index with the rows it was made from, and raises if they differ
        conn.execute("INSERT INTO fts_chunks(fts_chunks, rank) VALUES ('integrity-check', 1)")
    finally:
        conn.close()


def texts(store: PackStore, terms: str) -> list[str]:
    return [p.text for p in store.passages(store.matching(terms, 10))]


def test_what_is_saved_is_read_back(db: Path) -> None:
    with PackStore.open(db) as store:
        assert store.meta() == {MetaKey.RECIPE: "recipe-1", MetaKey.EMBEDDING_DIM: str(DIM)}
        assert store.sources() == {"otters.pdf": StoredSource(1, "h1"), "badgers.md": StoredSource(2, "h2")}
        assert store.counts() == PackCounts(sources=2, passages=3)
        assert store.documents() == [
            Document("badgers.md", "badgers", PageUnit.PART, 1),
            Document("otters.pdf", "otters", PageUnit.PAGE, 2),
        ]
        assert store.page_text("otters.pdf", 2) == "A holt."
        assert store.page_text("otters.pdf", 3) is None
    conn = connect(db)
    assert conn.execute("SELECT image_path, chunk_id FROM figures").fetchall() == [("figures/1.png", 2)]
    conn.close()


def test_saving_in_place_of_a_source_leaves_one_copy(db: Path) -> None:
    with PackStore.open_to_update(db) as store:
        store.save(badgers("Badgers sleep.", "h3"), replaces=store.sources()["badgers.md"].id)
        assert store.counts() == PackCounts(2, 3)
        assert store.sources()["badgers.md"].content_hash == "h3"
        assert texts(store, "dig") == []
        assert texts(store, "sleep") == ["Badgers sleep."]
        assert len(store.nearest([0.0, 0.0, 1.0], 10)) == 3
    check_keyword_index(db)


def test_removed_sources_leave_nothing_behind(db: Path) -> None:
    with PackStore.open_to_update(db) as store:
        store.remove([store.sources()["otters.pdf"].id])
        assert store.counts() == PackCounts(1, 1)
        assert store.page_text("otters.pdf", 1) is None
        assert texts(store, "otters OR holt") == []
        assert [p.text for p in store.passages(store.nearest([1.0, 0.0, 0.0], 10))] == ["Badgers dig."]
    check_keyword_index(db)
    conn = connect(db)
    assert conn.execute("SELECT COUNT(*) FROM figures").fetchone() == (0,)
    conn.close()


def test_finish_writes_the_meta_and_keeps_the_index_whole(db: Path) -> None:
    with PackStore.open(db) as store:
        store.finish({MetaKey.EMBEDDING_MODEL: "stub", MetaKey.EMBEDDING_DIM: str(DIM)})
    with PackStore.open(db) as store:
        assert store.meta()[MetaKey.EMBEDDING_MODEL] == "stub"
        assert store.meta()[MetaKey.RECIPE] == "recipe-1"
        assert texts(store, "swim") == ["Otters swim."]
    check_keyword_index(db)


def test_a_search_finds_passages_by_vector_and_by_word(db: Path) -> None:
    with PackStore.open(db) as store:
        nearest = store.nearest([0.9, 0.1, 0.0], 2)
        assert [(c.id, c.rank) for c in nearest] == [(1, 1), (2, 2)]
        assert nearest[0].score < nearest[1].score
        matching = store.matching('"badgers"', 10)
        assert [(c.id, c.rank) for c in matching] == [(3, 1)]
        assert store.matching("", 10) == []
        assert store.passages([]) == []
        assert store.passages([Candidate(3, 1, 0.5), Candidate(1, 2, 0.25)]) == [
            FoundPassage("Badgers dig.", "badgers.md", part=1, title="badgers", id=3, score=0.5),
            FoundPassage(
                "Otters swim.", "otters.pdf", 1, section="Life > Water", title="otters > Life > Water", id=1, score=0.25
            ),
        ]


def make_old(db: Path) -> None:
    """The layout of a pack made before titles and parts were stored."""
    conn = connect(db)
    conn.executescript(
        "DROP TABLE fts_chunks;"
        "ALTER TABLE chunks DROP COLUMN title;"
        "ALTER TABLE chunks DROP COLUMN part;"
        "CREATE VIRTUAL TABLE fts_chunks USING fts5(text, content='chunks', content_rowid='id');"
        "INSERT INTO fts_chunks(fts_chunks) VALUES ('rebuild');"
    )
    conn.close()


def test_a_pack_without_titles_or_parts_is_searched(db: Path) -> None:
    make_old(db)
    with PackStore.open(db) as store:
        found = store.passages(store.matching("badgers", 10))
    assert found == [FoundPassage("Badgers dig.", "badgers.md", id=3, score=found[0].score)]


def test_a_document_is_removed_from_a_pack_without_titles(db: Path) -> None:
    make_old(db)
    (db.parent / PACK_JSON).write_text(json.dumps({"name": "p", "chunk_count": 3, "kept": True}), encoding="utf-8")
    emitter = new_emitter()
    assert remove_source(db, "otters.pdf", emitter.emit) == 0
    assert_signal(emitter, "SOURCE_REMOVED", rel_path="otters.pdf")
    assert json.loads((db.parent / PACK_JSON).read_text()) == {
        "name": "p", "chunk_count": 1, "source_count": 1, "kept": True
    }
    with PackStore.open(db) as store:
        assert texts(store, "otters") == []
        assert texts(store, "badgers") == ["Badgers dig."]
    check_keyword_index(db)


def has_source_index(db: Path) -> bool:
    conn = connect(db)
    try:
        return conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'chunks_source'").fetchone() is not None
    finally:
        conn.close()


def test_only_opening_to_update_writes_the_missing_index(db: Path) -> None:
    conn = connect(db)
    conn.execute("DROP INDEX chunks_source")
    conn.close()
    before = db.read_bytes()
    with PackStore.open(db) as store:
        store.documents()
        store.passages(store.nearest([1.0, 0.0, 0.0], 3))
    assert db.read_bytes() == before
    with PackStore.open_to_update(db):
        pass
    assert has_source_index(db)


@pytest.mark.parametrize(
    ("held", "asked"), [("Dependencies are listed.", "dependency"), ("Badgers keep refactoring.", "refactor")]
)
def test_a_word_finds_its_plural_and_its_ing_form(tmp_path: Path, held: str, asked: str) -> None:
    with PackStore.create(tmp_path / PACK_DB, DIM, "recipe-1") as store:
        store.save(badgers(held))
        assert texts(store, asked) == [held]


def test_opening_to_search_leaves_an_old_index_as_it_was(db: Path) -> None:
    use_unstemmed_index(db)
    before = db.read_bytes()
    with PackStore.open(db) as store:
        assert texts(store, "badger") == []
        assert texts(store, "badgers") == ["Badgers dig."]
    assert db.read_bytes() == before
    with PackStore.open_to_update(db) as store:
        assert texts(store, "badger") == ["Badgers dig."]
    check_keyword_index(db)


def test_a_replaced_and_a_removed_document_leave_the_stemmed_index(db: Path) -> None:
    use_unstemmed_index(db)
    with PackStore.open_to_update(db) as store:
        store.save(badgers("Badgers sleep.", "h3"), replaces=store.sources()["badgers.md"].id)
        assert texts(store, "digging") == []
        assert texts(store, "sleeping") == ["Badgers sleep."]
    check_keyword_index(db)
    with PackStore.open_to_update(db) as store:
        store.remove([store.sources()["otters.pdf"].id])
        assert texts(store, "otter OR swimming OR holts") == []
        assert texts(store, "sleeping") == ["Badgers sleep."]
    check_keyword_index(db)


def test_an_index_that_cannot_be_made_again_is_left_as_it_was(db: Path) -> None:
    make_old(db)  # `chunks` has no titles, so a new index cannot be filled from it
    with pytest.raises(sqlite3.OperationalError, match="no such column"):
        PackStore.open_to_update(db)
    with PackStore.open(db) as store:
        assert texts(store, "badgers") == ["Badgers dig."]
    check_keyword_index(db)


@pytest.mark.parametrize("replaced", [None, "badgers.md"])
def test_a_save_that_fails_changes_nothing(db: Path, replaced: str | None) -> None:
    broken = otters()
    broken.rel_path = "voles.pdf"
    broken.passages[0].text = "Voles nibble."
    broken.vectors[1] = [1.0]  # refused after the first passage is in
    with PackStore.open(db) as store:
        sources = store.sources()
        old_id = sources[replaced].id if replaced else None
        with pytest.raises(sqlite3.OperationalError, match="Dimension mismatch"):
            store.save(broken, replaces=old_id)
    with PackStore.open(db) as store:
        assert store.sources() == sources
        assert store.counts() == PackCounts(2, 3)
        assert store.page_text("voles.pdf", 1) is None
        assert texts(store, "voles") == []
        assert texts(store, "badgers") == ["Badgers dig."]
    check_keyword_index(db)


@pytest.mark.parametrize(
    ("source", "says"), [(otters(), "(no text on this page)"), (badgers(), "(no text on this part)")]
)
def test_a_page_without_words_says_so(tmp_path: Path, source: IndexedSource, says: str) -> None:
    source.pages = [(1, "<!-- image -->")]
    with PackStore.create(tmp_path / PACK_DB, DIM, "recipe-1") as store:
        store.save(source)
    PackInfo(name="p").write(tmp_path)
    assert open_page(tmp_path, source.rel_path, 1).text == says
