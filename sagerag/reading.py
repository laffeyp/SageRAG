"""reading.py -- reading a pack back: its documents, and any one page of them.

A citation names a document and a page (or, for a source without pages, a part).
That is all `open_page` needs, so there is no other reference to keep.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from sagerag.build import book_title
from sagerag.schema import connect


@dataclass(frozen=True)
class Document:
    rel_path: str
    title: str
    unit: str  # "page" or "part"
    last: int  # the last page or part number; 0 when the pack holds none


@dataclass(frozen=True)
class Page:
    pack_name: str
    rel_path: str
    unit: str
    number: int
    last: int
    text: str


class PageError(Exception):
    """A page that cannot be opened. `reason` is PAGE_REFUSED's; the message says
    what can be opened instead."""

    def __init__(self, reason: str, message: str, **where):
        super().__init__(message)
        self.reason = reason
        self.where = where  # the PAGE_REFUSED fields that are known


def is_built(pack_dir) -> bool:
    return (Path(pack_dir) / "pack.db").is_file() and (Path(pack_dir) / "pack.json").is_file()


def pack_name(pack_dir) -> str:
    meta = json.loads((Path(pack_dir) / "pack.json").read_text(encoding="utf-8"))
    return meta.get("name", Path(pack_dir).name)


def _has_pages(conn) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'pages'").fetchone() is not None


def documents(pack_dir) -> list[Document]:
    conn = connect(Path(pack_dir) / "pack.db")
    try:
        last = "(SELECT MAX(number) FROM pages p WHERE p.source_id = s.id)" if _has_pages(conn) else "0"
        rows = conn.execute(
            f"SELECT s.rel_path, {last}, EXISTS(SELECT 1 FROM chunks c WHERE c.source_id = s.id "
            "AND c.page IS NOT NULL) FROM sources s ORDER BY s.rel_path"
        ).fetchall()
    finally:
        conn.close()
    return [Document(r, book_title(r), "page" if paged else "part", n or 0) for r, n, paged in rows]


def _find(docs: list[Document], asked: str) -> list[Document]:
    """The documents `asked` may mean: an exact path, else the same letters and
    digits, else the one title that contains them."""
    exact = [d for d in docs if d.rel_path == asked]
    if exact:
        return exact

    def key(s: str) -> str:
        return re.sub(r"[\W_]+", "", s.casefold())
    want = key(asked)
    if not want:
        return []
    same = [d for d in docs if want in (key(d.rel_path), key(d.title))]
    return same or [d for d in docs if want in key(d.rel_path)]


def open_page(pack_dir, document: str, number: int) -> Page:
    """One page (or part) of a document, whole. Raises PageError when there is none."""
    name = pack_name(pack_dir)
    docs = documents(pack_dir)
    found = _find(docs, document)
    if len(found) != 1:
        what = "matches more than one document" if found else "is not a document"
        listed = "; ".join(d.rel_path for d in found or docs)
        raise PageError("unknown_document", f"'{document}' {what} in {name}. Documents: {listed}",
                        pack_name=name, rel_path=document)
    doc = found[0]
    if not doc.last:
        raise PageError("no_pages", f"{name} was built before pages were stored. Rebuild it: sagerag build {name}",
                        pack_name=name, rel_path=doc.rel_path)
    if not 1 <= number <= doc.last:
        raise PageError("unknown_page", f"{doc.rel_path} has {doc.unit}s 1 to {doc.last}",
                        pack_name=name, rel_path=doc.rel_path, page=number)
    conn = connect(Path(pack_dir) / "pack.db")
    try:
        row = conn.execute(
            "SELECT p.text FROM pages p JOIN sources s ON p.source_id = s.id "
            "WHERE s.rel_path = ? AND p.number = ?", (doc.rel_path, number)).fetchone()
    finally:
        conn.close()
    text = row[0].replace("<!-- image -->", "").strip() if row else ""
    return Page(name, doc.rel_path, doc.unit, number, doc.last, text or f"(no text on this {doc.unit})")
