"""What a pack holds, written and read back.

A source is saved whole in one transaction: its passages, their vectors and keyword entries,
its pages and its figures. A citation names a document and a page, or a numbered part for a
source without pages, and `open_page` needs nothing else.
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

import sqlite_vec

from sagerag.document import ENCODING, PassageKind
from sagerag.exceptions import PageError, PageRefusal
from sagerag.packs.registry import PACK_DB, PACK_JSON, PackInfo
from sagerag.packs.schema import MetaKey, connect, create_schema
from sagerag.signals import Tag

NO_PAGES_COLUMN = "0"
NOT_LETTERS = "[\\W_]+"
NO_COLUMN = "NULL"
TITLE_COLUMN = "title"
PART_COLUMN = "part"

IMAGE_MARK = "<!-- image -->"  # what Docling writes where a picture was


def book_title(rel_path: str) -> str:
    """The book's name as its file gives it, with the file's punctuation taken out."""
    return " ".join(re.sub(r"[_-]+", " ", Path(rel_path).stem).split())


def _unfinished_sources(path: Path, recipe: str) -> tuple[dict[str, tuple[int, str]], int]:
    """The sources saved in an unfinished pack, and its vectors' dimension; none when it was
    built with other settings or cannot be read."""
    try:
        conn = connect(path)
        try:
            meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
            if meta.get(MetaKey.RECIPE) != recipe:
                return {}, 0
            rows = conn.execute("SELECT id, rel_path, content_hash FROM sources").fetchall()
            return {rel: (sid, ch) for sid, rel, ch in rows}, int(meta[MetaKey.EMBEDDING_DIM])
        finally:
            conn.close()
    except (sqlite3.Error, KeyError, ValueError):
        return {}, 0


def _new_pack(path: Path, dim: int, recipe: str):
    """An empty pack at `path`, marked with what it is being built with."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    conn = connect(path)
    create_schema(conn, dim=dim)
    conn.executemany(
        "INSERT INTO meta (key, value) VALUES (?, ?)", [(MetaKey.RECIPE, recipe), (MetaKey.EMBEDDING_DIM, str(dim))]
    )
    conn.commit()
    return conn


def _save_source(conn, source: tuple[str, str, str], pages, passages, titles, vectors, figures) -> None:
    """Insert one source and all that belongs to it. The caller commits."""
    source_id = conn.execute("INSERT INTO sources (path, rel_path, content_hash) VALUES (?, ?, ?)", source).lastrowid
    conn.executemany(
        "INSERT INTO pages (source_id, number, text) VALUES (?, ?, ?)", [(source_id, n, text) for n, text in pages]
    )
    captioned = {}  # the passage that holds each figure's caption
    for p, title, vector in zip(passages, titles, vectors):
        end = len(p.text) if p.char_end is None else p.char_end
        chunk_id = conn.execute(
            "INSERT INTO chunks (source_id, text, char_start, char_end, section, kind, page, title, part) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (source_id, p.text, p.char_start, end, p.section, p.kind, p.page, title, p.part),
        ).lastrowid
        if p.figure is not None:
            captioned[p.figure.image_path] = chunk_id
        conn.execute(
            "INSERT INTO vec_chunks (rowid, embedding) VALUES (?, ?)", (chunk_id, sqlite_vec.serialize_float32(vector))
        )
        conn.execute("INSERT INTO fts_chunks (rowid, title, text) VALUES (?, ?, ?)", (chunk_id, title, p.text))
    conn.executemany(
        "INSERT INTO figures (source_id, page, bbox, caption, image_path, chunk_id) VALUES (?, ?, ?, ?, ?, ?)",
        [(source_id, f.page, f.bbox, f.caption, f.image_path, captioned.get(f.image_path)) for f in figures],
    )


def _unindex(conn, source_id: int) -> None:
    """Take one source out of the keyword index. An external-content FTS5 table is told the
    values it indexed, so this comes before the rows themselves are deleted."""
    conn.execute(
        "INSERT INTO fts_chunks (fts_chunks, rowid, title, text) "
        "SELECT 'delete', id, title, text FROM chunks WHERE source_id = ?",
        (source_id,),
    )


def _delete_source_rows(conn, source_id: int) -> None:
    """Delete one source's chunks, their vectors, and its figures (vec0 has no rebuild,
    so its rows go explicitly by rowid; the keyword index is the caller's: `_unindex`
    before, or a rebuild after)."""
    chunk_ids = [r[0] for r in conn.execute("SELECT id FROM chunks WHERE source_id = ?", (source_id,))]
    for cid in chunk_ids:
        conn.execute("DELETE FROM vec_chunks WHERE rowid = ?", (cid,))
    conn.execute("DELETE FROM figures WHERE source_id = ?", (source_id,))
    conn.execute("DELETE FROM pages WHERE source_id = ?", (source_id,))
    conn.execute("DELETE FROM chunks WHERE source_id = ?", (source_id,))
    conn.execute("DELETE FROM sources WHERE id = ?", (source_id,))


def remove_source(pack_path, rel_path: str, emit) -> int:
    """Drop one document from a built pack: delete its chunk, vector, figure, and
    source rows, rebuild the keyword index from what remains, and update the
    pack.json counts. Emits SOURCE_REMOVED. Returns 0 on success, 1 if the pack
    is not built or the document is not in it. The other documents' rows are
    untouched.
    """
    pack_path = Path(pack_path)
    if not pack_path.is_file():
        return 1
    conn = connect(pack_path)
    try:
        row = conn.execute("SELECT id FROM sources WHERE rel_path = ?", (rel_path,)).fetchone()
        if row is None:
            return 1
        _delete_source_rows(conn, int(row[0]))
        conn.execute("INSERT INTO fts_chunks(fts_chunks) VALUES ('rebuild')")
        conn.commit()
        source_count = conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0]
        chunk_count = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    finally:
        conn.close()
    emit(Tag.SOURCE_REMOVED, rel_path=rel_path)
    raw_path = pack_path.parent / PACK_JSON
    if raw_path.is_file():  # the counts alone change, so whatever else is there is kept
        raw = json.loads(raw_path.read_text(encoding=ENCODING))
        raw.update(source_count=source_count, chunk_count=chunk_count)
        raw_path.write_text(json.dumps(raw, indent=2) + "\n", encoding=ENCODING)
    return 0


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


def _has_pages(conn) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'pages'").fetchone() is not None


def documents(pack_dir) -> list[Document]:
    conn = connect(Path(pack_dir) / PACK_DB)
    try:
        last = "(SELECT MAX(number) FROM pages p WHERE p.source_id = s.id)" if _has_pages(conn) else NO_PAGES_COLUMN
        rows = conn.execute(
            f"SELECT s.rel_path, {last}, EXISTS(SELECT 1 FROM chunks c WHERE c.source_id = s.id "
            "AND c.page IS NOT NULL) FROM sources s ORDER BY s.rel_path"
        ).fetchall()
    finally:
        conn.close()
    return [Document(r, book_title(r), PageUnit.PAGE if paged else PageUnit.PART, n or 0) for r, n, paged in rows]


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


PAGE_LIMIT = 5  # pages a client may open for each question: about 2,600 tokens, less than one full search


def open_page(pack_dir, document: str, number: int) -> Page:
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
    conn = connect(Path(pack_dir) / PACK_DB)
    try:
        row = conn.execute(
            "SELECT p.text FROM pages p JOIN sources s ON p.source_id = s.id WHERE s.rel_path = ? AND p.number = ?",
            (doc.rel_path, number),
        ).fetchone()
    finally:
        conn.close()
    text = row[0].replace(IMAGE_MARK, "").strip() if row else ""
    return Page(name, doc.rel_path, doc.unit, number, doc.last, text or f"(no text on this {doc.unit})")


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


def _dense(conn, qvec: list[float], k: int) -> list[Candidate]:
    rows = conn.execute(
        "SELECT rowid, distance FROM vec_chunks WHERE embedding MATCH ? ORDER BY distance LIMIT ?",
        (sqlite_vec.serialize_float32(qvec), k),
    ).fetchall()
    return [Candidate(rowid, rank, distance) for rank, (rowid, distance) in enumerate(rows, 1)]


def _fetch(conn, fused: list[Candidate]) -> list[FoundPassage]:
    if not fused:
        return []
    marks = ",".join("?" * len(fused))
    # A pack built before schema 3 has neither column; it is searched without them.
    has = {r[1] for r in conn.execute("PRAGMA table_info(chunks)")}
    title, part = (c if c in has else NO_COLUMN for c in (TITLE_COLUMN, PART_COLUMN))
    found = {
        row[0]: row[1:]
        for row in conn.execute(
            f"SELECT c.id, c.text, s.rel_path, c.page, {part}, c.section, {title}, c.kind FROM chunks c "
            f"JOIN sources s ON c.source_id = s.id WHERE c.id IN ({marks})",
            [c.id for c in fused],
        )
    }
    return [FoundPassage(*found[c.id], id=c.id, score=c.score) for c in fused]
