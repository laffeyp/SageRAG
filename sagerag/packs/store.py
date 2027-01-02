"""What a pack holds, written and read back.

A source is saved whole in one transaction: its passages, their vectors and keyword entries,
its pages and its figures. A citation names a document and a page, or a numbered part for a
source without pages, and `open_page` needs nothing else.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, NamedTuple

import sqlite_vec

from sagerag.document import ENCODING, Figure, Passage, PassageKind
from sagerag.exceptions import PageError, PageRefusal
from sagerag.packs.registry import FIGURES_FOLDER, PACK_DB, PACK_JSON, PREVIOUS_DB, UNFINISHED_DB, PackInfo
from sagerag.packs.schema import CREATE_KEYWORD_INDEX, TOKENIZER, MetaKey, connect, create_schema
from sagerag.signals import Emit, Tag

NO_PAGES_COLUMN = "0"
NOT_LETTERS = "[\\W_]+"
NO_COLUMN = "NULL"
TITLE_COLUMN = "title"
PART_COLUMN = "part"
BEGIN = "BEGIN"  # sqlite3 opens no transaction of its own before a DROP or a CREATE
REBUILD_KEYWORD_INDEX = "INSERT INTO fts_chunks(fts_chunks) VALUES ('rebuild')"  # from the text in `chunks`
NUMBERED_PICTURE = re.compile(r"[0-9]+\.png")  # the name a build gives a picture

IMAGE_MARK = "<!-- image -->"  # what Docling writes where a picture was
PAGE_LIMIT = 5  # pages a client may open for each question: about 2,600 tokens, less than one full search


@dataclass(frozen=True)
class StoredSource:
    """A source as the pack holds it: its row, and the hash of the file it was made from."""

    id: int
    content_hash: str


@dataclass
class IndexedSource:
    """A document ready to be saved: `titles` and `vectors` go with `passages`, one for each."""

    path: str
    rel_path: str
    content_hash: str
    pages: list[tuple[int, str]]
    passages: list[Passage]
    titles: list[str]
    vectors: list[list[float]]
    figures: list[Figure]


class PackCounts(NamedTuple):
    """How much a pack holds."""

    sources: int
    passages: int


def book_title(rel_path: str) -> str:
    """The book's name as its file gives it, with the file's punctuation taken out."""
    return " ".join(re.sub(r"[_-]+", " ", Path(rel_path).stem).split())


class PageUnit(StrEnum):
    """What a document is numbered in."""

    PAGE = "page"
    PART = "part"  # for a source without pages


@dataclass(frozen=True)
class Document:
    rel_path: str
    title: str
    unit: PageUnit
    last: int  # the last page or part number; 0 when the pack holds none


@dataclass(frozen=True)
class Page:
    pack_name: str
    rel_path: str
    unit: PageUnit
    number: int
    last: int
    text: str


@dataclass(frozen=True)
class Candidate:
    """A passage's place in one ranked list, and the number that put it there: a distance
    (less is nearer), a bm25 score (less is better), or a fused score (more is better)."""

    id: int
    rank: int
    score: float


@dataclass(frozen=True)
class FoundPassage:
    """A passage a search found, with what is needed to cite it."""

    text: str
    rel_path: str
    page: int | None = None
    part: int | None = None  # the numbered part, for a source without pages
    section: str | None = None
    title: str | None = None  # the title path it was indexed under
    kind: str = PassageKind.PARAGRAPH
    id: int = 0
    score: float = 0.0
    rerank_score: float | None = None


class PackStore:
    """One pack's database: the only code that knows its tables. Used in a `with`."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    @classmethod
    def open(cls, path: Path) -> PackStore:
        """The pack as it is. Nothing is written, so a pack of an old layout is searched as it is."""
        return cls(connect(path))

    @classmethod
    def open_to_update(cls, path: Path) -> PackStore:
        """The pack, brought up to date: the `chunks_source` index is added if it is missing, and
        a keyword index that does not stem words is made again from the passages."""
        conn = connect(path)
        conn.execute("CREATE INDEX IF NOT EXISTS chunks_source ON chunks(source_id)")
        made_by = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'fts_chunks'").fetchone()[0]
        if TOKENIZER not in made_by:
            with conn:  # all or nothing: a failure leaves the old index
                conn.execute(BEGIN)
                conn.execute("DROP TABLE fts_chunks")
                conn.execute(CREATE_KEYWORD_INDEX)
                conn.execute(REBUILD_KEYWORD_INDEX)
        return cls(conn)

    @classmethod
    def create(cls, path: Path, dim: int, recipe: str) -> PackStore:
        """An empty pack at `path`, marked with what it is being built with."""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.unlink(missing_ok=True)
        conn = connect(path)
        create_schema(conn, dim=dim)
        with conn:
            conn.executemany(
                "INSERT INTO meta (key, value) VALUES (?, ?)",
                [(MetaKey.RECIPE, recipe), (MetaKey.EMBEDDING_DIM, str(dim))],
            )
        return cls(conn)

    def __enter__(self) -> PackStore:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the database. What is not committed is dropped."""
        self._conn.close()

    def meta(self) -> dict[str, str]:
        return dict(self._conn.execute("SELECT key, value FROM meta").fetchall())

    def sources(self) -> dict[str, StoredSource]:
        """Every source, by its path in the folder it was built from."""
        rows = self._conn.execute("SELECT id, rel_path, content_hash FROM sources")
        return {rel_path: StoredSource(source_id, content_hash) for source_id, rel_path, content_hash in rows}

    def counts(self) -> PackCounts:
        return PackCounts(
            self._conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0],
            self._conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0],
        )

    def image_paths(self) -> list[str]:
        """The `image_path` of every figure the pack holds."""
        return [row[0] for row in self._conn.execute("SELECT image_path FROM figures")]

    def documents(self) -> list[Document]:
        last = "(SELECT MAX(number) FROM pages p WHERE p.source_id = s.id)" if self._has_pages() else NO_PAGES_COLUMN
        rows = self._conn.execute(
            f"SELECT s.rel_path, {last}, EXISTS(SELECT 1 FROM chunks c WHERE c.source_id = s.id "
            "AND c.page IS NOT NULL) FROM sources s ORDER BY s.rel_path"
        ).fetchall()
        return [Document(r, book_title(r), PageUnit.PAGE if paged else PageUnit.PART, n or 0) for r, n, paged in rows]

    def _has_pages(self) -> bool:
        return self._conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'pages'").fetchone() is not None

    def page_text(self, rel_path: str, number: int) -> str | None:
        """A page or part as it was stored; None when there is none."""
        row = self._conn.execute(
            "SELECT p.text FROM pages p JOIN sources s ON p.source_id = s.id WHERE s.rel_path = ? AND p.number = ?",
            (rel_path, number),
        ).fetchone()
        return row[0] if row else None

    def save(self, source: IndexedSource, *, replaces: int | None = None) -> None:
        """Save one source whole, in place of the source `replaces` if given: all of it or nothing."""
        with self._conn:
            if replaces is not None:
                self._unindex(replaces)
                self._delete_source_rows(replaces)
            self._insert(source)

    def _insert(self, source: IndexedSource) -> None:
        source_id = self._conn.execute(
            "INSERT INTO sources (path, rel_path, content_hash) VALUES (?, ?, ?)",
            (source.path, source.rel_path, source.content_hash),
        ).lastrowid
        assert source_id is not None  # an INSERT sets it
        self._conn.executemany(
            "INSERT INTO pages (source_id, number, text) VALUES (?, ?, ?)",
            [(source_id, number, text) for number, text in source.pages],
        )
        captioned: dict[str, int] = {}  # the passage that holds each figure's caption
        for passage, title, vector in zip(source.passages, source.titles, source.vectors):
            chunk_id = self._insert_passage(source_id, passage, title, vector)
            if passage.figure is not None:
                captioned[passage.figure.image_path] = chunk_id
        self._conn.executemany(
            "INSERT INTO figures (source_id, page, bbox, caption, image_path, chunk_id) VALUES (?, ?, ?, ?, ?, ?)",
            [
                (source_id, f.page, f.bbox, f.caption, f.image_path, captioned.get(f.image_path))
                for f in source.figures
            ],
        )

    def _insert_passage(self, source_id: int, p: Passage, title: str, vector: list[float]) -> int:
        """Insert a passage, its vector and its keyword entry; return its id."""
        end = len(p.text) if p.char_end is None else p.char_end
        chunk_id = self._conn.execute(
            "INSERT INTO chunks (source_id, text, char_start, char_end, section, kind, page, title, part) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (source_id, p.text, p.char_start, end, p.section, p.kind, p.page, title, p.part),
        ).lastrowid
        assert chunk_id is not None  # an INSERT sets it
        self._conn.execute(
            "INSERT INTO vec_chunks (rowid, embedding) VALUES (?, ?)", (chunk_id, sqlite_vec.serialize_float32(vector))
        )
        self._conn.execute("INSERT INTO fts_chunks (rowid, title, text) VALUES (?, ?, ?)", (chunk_id, title, p.text))
        return chunk_id

    def remove(self, source_ids: Iterable[int]) -> None:
        """Delete sources and all that belongs to them, in one transaction. The keyword index is
        rebuilt from what remains, which works on a pack of any layout."""
        ids = list(source_ids)
        if not ids:
            return
        with self._conn:
            for source_id in ids:
                self._delete_source_rows(source_id)
            self._conn.execute(REBUILD_KEYWORD_INDEX)

    def _unindex(self, source_id: int) -> None:
        """Take one source out of the keyword index. An external-content FTS5 table is told the
        values it indexed, so this comes before the rows themselves are deleted."""
        self._conn.execute(
            "INSERT INTO fts_chunks (fts_chunks, rowid, title, text) "
            "SELECT 'delete', id, title, text FROM chunks WHERE source_id = ?",
            (source_id,),
        )

    def _delete_source_rows(self, source_id: int) -> None:
        """Delete one source's chunks, their vectors, and its figures (vec0 has no rebuild,
        so its rows go explicitly by rowid; the keyword index is the caller's: `_unindex`
        before, or a rebuild after)."""
        chunk_ids = [r[0] for r in self._conn.execute("SELECT id FROM chunks WHERE source_id = ?", (source_id,))]
        for cid in chunk_ids:
            self._conn.execute("DELETE FROM vec_chunks WHERE rowid = ?", (cid,))
        self._conn.execute("DELETE FROM figures WHERE source_id = ?", (source_id,))
        self._conn.execute("DELETE FROM pages WHERE source_id = ?", (source_id,))
        self._conn.execute("DELETE FROM chunks WHERE source_id = ?", (source_id,))
        self._conn.execute("DELETE FROM sources WHERE id = ?", (source_id,))

    def finish(self, meta: Mapping[MetaKey, str]) -> None:
        """Optimize the keyword index, write `meta`, and commit."""
        with self._conn:
            self._conn.execute("INSERT INTO fts_chunks(fts_chunks) VALUES ('optimize')")
            self._conn.executemany("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", meta.items())

    def nearest(self, vector: Sequence[float], limit: int) -> list[Candidate]:
        """The passages whose vectors are nearest to `vector`, nearest first."""
        rows = self._conn.execute(
            "SELECT rowid, distance FROM vec_chunks WHERE embedding MATCH ? ORDER BY distance LIMIT ?",
            (sqlite_vec.serialize_float32(vector), limit),
        ).fetchall()
        return [Candidate(rowid, rank, distance) for rank, (rowid, distance) in enumerate(rows, 1)]

    def matching(self, terms: str, limit: int) -> list[Candidate]:
        """The passages the FTS5 MATCH string `terms` finds, best first; "" finds nothing."""
        if not terms:
            return []
        rows = self._conn.execute(
            "SELECT rowid, bm25(fts_chunks) AS s FROM fts_chunks WHERE fts_chunks MATCH ? ORDER BY s LIMIT ?",
            (terms, limit),
        ).fetchall()
        return [Candidate(rowid, rank, bm25) for rank, (rowid, bm25) in enumerate(rows, 1)]

    def passages(self, candidates: Sequence[Candidate]) -> list[FoundPassage]:
        """The passages the candidates name, in their order, each with its candidate's score."""
        if not candidates:
            return []
        marks = ",".join("?" * len(candidates))
        # A pack built before schema 3 has neither column; it is searched without them.
        has = {r[1] for r in self._conn.execute("PRAGMA table_info(chunks)")}
        title, part = (c if c in has else NO_COLUMN for c in (TITLE_COLUMN, PART_COLUMN))
        found = {
            row[0]: row[1:]
            for row in self._conn.execute(
                f"SELECT c.id, c.text, s.rel_path, c.page, {part}, c.section, {title}, c.kind FROM chunks c "
                f"JOIN sources s ON c.source_id = s.id WHERE c.id IN ({marks})",
                [c.id for c in candidates],
            )
        }
        return [_found_passage(found[c.id], c) for c in candidates]


def _found_passage(row: tuple[Any, ...], candidate: Candidate) -> FoundPassage:
    text, rel_path, page, part, section, title, kind = row
    return FoundPassage(text, rel_path, page, part, section, title, kind, id=candidate.id, score=candidate.score)


def documents(pack_dir: Path | str) -> list[Document]:
    with PackStore.open(Path(pack_dir) / PACK_DB) as store:
        return store.documents()


def _find(docs: list[Document], asked: str) -> list[Document]:
    """The documents `asked` may mean: an exact path, else the same letters and
    digits, else the one title that contains them."""
    exact = [d for d in docs if d.rel_path == asked]
    if exact:
        return exact

    def key(s: str) -> str:
        return re.sub(NOT_LETTERS, "", s.casefold())

    want = key(asked)
    if not want:
        return []
    same = [d for d in docs if want in (key(d.rel_path), key(d.title))]
    return same or [d for d in docs if want in key(d.rel_path)]


def open_page(pack_dir: Path | str, document: str, number: int) -> Page:
    """One page (or part) of a document, whole. Raises PageError when there is none."""
    name = PackInfo.read(Path(pack_dir)).name
    docs = documents(pack_dir)
    found = _find(docs, document)
    if len(found) != 1:
        what = "matches more than one document" if found else "is not a document"
        listed = "; ".join(d.rel_path for d in found or docs)
        raise PageError(
            PageRefusal.UNKNOWN_DOCUMENT,
            f"'{document}' {what} in {name}. Documents: {listed}",
            pack_name=name,
            rel_path=document,
        )
    doc = found[0]
    if not doc.last:
        raise PageError(
            PageRefusal.NO_PAGES,
            f"{name} was built before pages were stored. Rebuild it: sagerag build {name}",
            pack_name=name,
            rel_path=doc.rel_path,
        )
    if not 1 <= number <= doc.last:
        raise PageError(
            PageRefusal.UNKNOWN_PAGE,
            f"{doc.rel_path} has {doc.unit}s 1 to {doc.last}",
            pack_name=name,
            rel_path=doc.rel_path,
            page=number,
        )
    with PackStore.open(Path(pack_dir) / PACK_DB) as store:
        stored = store.page_text(doc.rel_path, number)
    text = (stored or "").replace(IMAGE_MARK, "").strip()
    return Page(name, doc.rel_path, doc.unit, number, doc.last, text or f"(no text on this {doc.unit})")


def delete_stray_pictures(pack_dir: Path) -> None:
    """Delete the numbered pictures in the pack's `figures/` that none of its databases points to.
    Every file stays when there is no `pack.db`, when a database that is there cannot be read,
    or when `figures/` is a link to another folder."""
    figures = pack_dir / FIGURES_FOLDER
    if figures.is_symlink() or not figures.is_dir() or not (pack_dir / PACK_DB).is_file():
        return
    kept: set[str] = set()
    try:
        for database in (pack_dir / name for name in (PACK_DB, PREVIOUS_DB, UNFINISHED_DB)):
            if database.exists():
                with PackStore.open(database) as store:
                    kept.update(Path(image_path).name for image_path in store.image_paths())
    except Exception:  # noqa: BLE001 - a database that cannot be read, in any way, keeps every file
        return
    for picture in figures.iterdir():
        if not NUMBERED_PICTURE.fullmatch(picture.name) or picture.name in kept:
            continue
        if picture.is_file() and not picture.is_symlink():
            with suppress(OSError):  # a file that will not go stays; the work before it is done
                picture.unlink()


def remove_source(pack_path: Path | str, rel_path: str, emit: Emit) -> int:
    """Drop one document from a built pack: delete its chunk, vector, figure, and
    source rows, rebuild the keyword index from what remains, and update the
    pack.json counts. Emits SOURCE_REMOVED. Returns 0 on success, 1 if the pack
    is not built or the document is not in it. The other documents' rows are
    untouched. Its pictures stay until the next build finishes: one may be under
    way, with pictures written that no database points to yet.
    """
    pack_path = Path(pack_path)
    if not pack_path.is_file():
        return 1
    with PackStore.open(pack_path) as store:
        found = store.sources().get(rel_path)
        if found is None:
            return 1
        store.remove([found.id])
        counts = store.counts()
    emit(Tag.SOURCE_REMOVED, rel_path=rel_path)
    raw_path = pack_path.parent / PACK_JSON
    if raw_path.is_file():  # the counts alone change, so whatever else is there is kept
        raw = json.loads(raw_path.read_text(encoding=ENCODING))
        raw.update(source_count=counts.sources, chunk_count=counts.passages)
        raw_path.write_text(json.dumps(raw, indent=2) + "\n", encoding=ENCODING)
    return 0
