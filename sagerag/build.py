"""build.py -- the build pipeline: one pack, end to end (spec sections 1-4).

`build_pack` walks a source dir, reads and hashes each file, extracts it to Markdown through an
injected `Extractor` (sagerag/extraction.py; a file with no extractor or a failing
extractor is skipped), chunks the result, embeds every chunk through an injected
`Embedder` (sagerag/embedding.py), writes pack.db and pack.json, and emits the build_run signal
trace through an injected `emit` (the strict emitter's `.emit`).

Both collaborators are injected. This module imports no embedding backend and
defaults to none: a caller that wants vectors passes an Embedder. The pipeline owns the SOURCE_* and EMBED_BATCH_* tags; the
embedder is transport only.

Not in this sprint: SOURCE_UNCHANGED / incremental rebuild (sources_unchanged
is always 0), build_report.json.

Exit codes: 0 clean, 2 a file was skipped, 1 unrecoverable (missing source
dir, embed failure).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import sqlite_vec

from sagerag.captioning import Captioner, default_captioner
from sagerag.chunking import SECTION_SEP, chunk_document
from sagerag.embedding import Embedder
from sagerag.extraction import Extractor, NoExtractor, default_extractor, page_at
from sagerag.schema import connect, create_schema
from sagerag.titles import at_an_end, in_contents_or_index, is_page_list, is_toc_like, path_at, title_paths

VOCAB_VERSION = "0.7"
SCHEMA_VERSION = "3"  # titles indexed, pages stored; a pack at an older version rebuilds fresh
PART_CHARS = 2500  # a source without pages is kept in parts about as long as a printed page
BATCH_SIZE = 64

# Chunking parameters by content profile, from published defaults (the
# 2026-12-10 content-profiles Decision). `target` is the per-chunk token budget,
# `overlap` the fraction carried between chunks. A pack picks its profile at
# `add`; the profile replaces the single fixed budget.
PROFILES = {
    "prose": {"target": 400, "overlap": 0.15},
    "technical": {"target": 700, "overlap": 0.15},
    "code": {"target": 200, "overlap": 0.0},
}
DEFAULT_PROFILE = "technical"

@dataclass
class _FigureRec:
    page: int
    bbox: str
    caption: str  # the stored caption: the VLM caption if captioned, else the nearby document caption
    image_path: str  # relative to the pack directory
    chunk_id: int | None = None


@dataclass
class _Item:
    """One row destined for `chunks`; `figure` is set on a figure_caption chunk."""

    text: str
    char_start: int
    char_end: int
    section: str | None
    kind: str
    figure: _FigureRec | None
    page: int | None = None  # page of the chunk's first char; None for a pageless source
    part: int | None = None  # numbered part, for a pageless source


def _handle_figures(result, rel_path, figures_dir, n, captioner, emit, items):
    """Store, caption, and signal every figure of one source; return the next figure number.

    Appends a figure_caption _Item to `items` per captioned figure. Returns (n, [_FigureRec]).
    """
    recs: list[_FigureRec] = []
    for fig in result.figures:
        n += 1
        figures_dir.mkdir(parents=True, exist_ok=True)
        (figures_dir / f"{n}.png").write_bytes(fig.image_png)
        rec = _FigureRec(fig.page, fig.bbox, fig.caption, f"figures/{n}.png")
        recs.append(rec)
        if captioner is None:
            emit("FIGURE_UNCAPTIONED", rel_path=rel_path, page=fig.page, reason="captions_off")
            continue
        try:
            caption = captioner(fig.image_png, fig.caption)
            if not isinstance(caption, str) or not caption.strip():
                raise ValueError("empty caption")
        except Exception as exc:  # captioner is injected; any failure keeps the figure
            emit(
                "FIGURE_UNCAPTIONED", rel_path=rel_path, page=fig.page,
                reason=f"caption_failed: {type(exc).__name__}: {exc}"[:300],
            )
            continue
        rec.caption = caption
        items.append(_Item(caption, 0, len(caption), None, "figure_caption", rec, fig.page))
        emit(
            "FIGURE_CAPTIONED", rel_path=rel_path, page=fig.page,
            caption_chars=len(caption), model=captioner.model,
        )
    # figure_count counts pictures the extractor could not render to an image.
    for _ in range(result.figure_count - len(result.figures)):
        emit("FIGURE_UNCAPTIONED", rel_path=rel_path, page=0, reason="no_image")
    return n, recs


def book_title(rel_path: str) -> str:
    """The book's name as its file gives it, with the file's punctuation taken out."""
    return " ".join(re.sub(r"[_-]+", " ", Path(rel_path).stem).split())


def split_parts(text: str) -> list[tuple[int, int, str]]:
    """(number, char_start, text) of a pageless source, cut between paragraphs into
    parts of about PART_CHARS. The parts join back into the whole text."""
    parts, start = [], 0
    while start < len(text):
        end = len(text)
        if end - start > PART_CHARS * 1.5:
            near = [m.end() for m in re.finditer(r"\n\s*\n", text[start:start + PART_CHARS * 2])]
            end = start + (min(near, key=lambda e: abs(e - PART_CHARS)) if near else PART_CHARS)
        parts.append((len(parts) + 1, start, text[start:end]))
        start = end
    return parts


def _is_front_or_back(text: str, path, page, last_page) -> bool:
    """True for a contents page or a back index: it names every topic and explains none."""
    if is_toc_like(text) or in_contents_or_index(path, page, last_page):
        return True
    return is_page_list(text) and at_an_end(page, last_page)


def _page_start(result, page) -> int:
    """Where `page` begins in the Markdown: the start of the last page at or before it."""
    return max((o for o, p in result.page_map or [] if p <= (page or 0)), default=0)


def _table_offset(result, table) -> int:
    """Where in the Markdown a lifted table stood: its page's start, plus the text of
    that page before it."""
    start = _page_start(result, table.page)
    page = dict(result.pages).get(table.page, "")
    at = page.find(table.markdown)
    before = page[:at] if at > 0 else ""
    for other in result.tables:
        if other.page == table.page:
            before = before.replace(other.markdown + "\n\n", "")
    return start + len(before)


def _read_source(path: Path) -> tuple[bytes, str]:
    data = path.read_bytes()
    return data, hashlib.sha256(data).hexdigest()


_WORKER_EXTRACTOR = None


def _worker_init(*reading) -> None:
    """Build one default Extractor per pool worker, reused across its files."""
    global _WORKER_EXTRACTOR
    try:
        from transformers.utils import logging as hf_logging
        hf_logging.disable_progress_bar()  # a loading bar from every worker says nothing useful
    except ImportError:
        pass
    _WORKER_EXTRACTOR = default_extractor(*reading)


def _extract_file(path_str: str) -> dict:
    """Pool worker: read, hash, and extract one file into a picklable outcome.

    Signals are emitted by the main process in file order, never here, so the
    trace and figure numbering do not depend on worker scheduling.
    """
    path = Path(path_str)
    data = path.read_bytes()
    content_hash = hashlib.sha256(data).hexdigest()
    try:
        result = _WORKER_EXTRACTOR.extract(path)
    except NoExtractor:
        return {"content_hash": content_hash, "byte_count": len(data), "result": None, "skip": "no_extractor"}
    except Exception:
        return {"content_hash": content_hash, "byte_count": len(data), "result": None, "skip": "extractor_error"}
    return {"content_hash": content_hash, "byte_count": len(data), "result": result, "skip": None}


def _extract_file_serial(path: Path, extractor: Extractor) -> dict:
    """Serial sibling of `_extract_file`, using an injected extractor (tests, in-place)."""
    data = path.read_bytes()
    content_hash = hashlib.sha256(data).hexdigest()
    try:
        result = extractor.extract(path)
    except NoExtractor:
        return {"content_hash": content_hash, "byte_count": len(data), "result": None, "skip": "no_extractor"}
    except Exception:
        return {"content_hash": content_hash, "byte_count": len(data), "result": None, "skip": "extractor_error"}
    return {"content_hash": content_hash, "byte_count": len(data), "result": result, "skip": None}


def _max_figure_number(figures_dir: Path) -> int:
    """Highest N among figures/<N>.png, so new figures never overwrite a kept one."""
    if not figures_dir.is_dir():
        return 0
    nums = [int(p.stem) for p in figures_dir.glob("*.png") if p.stem.isdigit()]
    return max(nums) if nums else 0


def _delete_source_rows(conn, source_id: int) -> None:
    """Delete one source's chunks, their vectors, and its figures (vec0 has no rebuild,
    so its rows go explicitly by rowid; the external-content FTS index is rebuilt by the
    caller from the current chunks after all deletes and inserts)."""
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
    untouched. Reuses the sprint-018 per-source delete.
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
    emit("SOURCE_REMOVED", rel_path=rel_path)
    pack_json = pack_path.parent / "pack.json"
    if pack_json.is_file():
        meta = json.loads(pack_json.read_text(encoding="utf-8"))
        meta["source_count"] = source_count
        meta["chunk_count"] = chunk_count
        pack_json.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return 0


def build_pack(
    *,
    pack_name: str,
    source_dir,
    pack_path,
    emit,
    embedder: Embedder,
    profile: str = DEFAULT_PROFILE,
    label: str | None = None,
    extractor: Extractor | None = None,
    captioner: Captioner | None = None,
    captions: bool = False,
    structure: str = "docling",
    workers: int | None = None,
) -> int:
    """Build one pack; emit the build_run trace; return the exit code."""
    if profile not in PROFILES:
        raise ValueError(f"profile must be one of {sorted(PROFILES)}, got {profile!r}")
    started = time.monotonic()
    source_dir = Path(source_dir)
    pack_path = Path(pack_path)
    target_tokens = PROFILES[profile]["target"]
    overlap = PROFILES[profile]["overlap"]
    chunk_tokenizer = embedder.chunk_tokenizer() if hasattr(embedder, "chunk_tokenizer") else None
    chunk_tokenizer_name = getattr(chunk_tokenizer, "name", None) or "cl100k_base"
    injected_extractor = extractor
    # How a PDF is read: by Docling's structure, or by ours (sagerag/extraction.py).
    reading = (structure, embedder.model, target_tokens)
    extractor = extractor or default_extractor(*reading)
    # A vision model's caption is not the book's text, so it is made only when asked
    # for. The figure and the book's own caption are kept either way.
    if captioner is None and captions:
        captioner = default_captioner()
    captions = captioner is not None
    figures_dir = pack_path.parent / "figures"
    figure_n = 0

    emit("BUILD_STARTED", pack_name=pack_name, vocab_version=VOCAB_VERSION,
         **({"label": label} if label else {}))

    def complete(built, unchanged, removed, skipped, chunk_count, exit_code) -> int:
        emit(
            "BUILD_COMPLETE",
            sources_built=built,
            sources_unchanged=unchanged,
            sources_skipped=skipped,
            sources_removed=removed,
            chunk_count=chunk_count,
            elapsed_seconds=round(time.monotonic() - started, 4),
            exit_code=exit_code,
        )
        return exit_code

    if not source_dir.is_dir():
        return complete(0, 0, 0, 0, 0, 1)

    files = sorted(p for p in source_dir.rglob("*") if p.is_file())
    rels = [p.relative_to(source_dir).as_posix() for p in files]
    hashes = {rel: _read_source(p)[1] for p, rel in zip(files, rels)}
    pack_json_path = pack_path.parent / "pack.json"

    # Reuse an existing pack.db in place only when the same embedding model and
    # the same chunking profile and tokenizer built it at the same schema (the
    # meta marker); otherwise rebuild fresh -- vectors from two models must never
    # mix, and a changed profile must re-chunk every source (a content hash is
    # unchanged across a profile change, so an incremental skip would keep the old
    # chunks). The 2026-12-04 sprint-004 unlink decision named this revisit.
    existing: dict[str, tuple[int, str]] = {}  # rel_path -> (source_id, content_hash)
    in_place = False
    existing_dim = 0
    if pack_path.exists() and pack_json_path.is_file():
        try:
            meta = json.loads(pack_json_path.read_text(encoding="utf-8"))
            emb = meta.get("embedding", {})
            probe = connect(pack_path)
            try:
                marker = dict(probe.execute("SELECT key, value FROM meta").fetchall())
                chunk_meta = meta.get("chunking", {})
                if (emb.get("model") == embedder.model
                        and marker.get("schema_version") == SCHEMA_VERSION
                        and chunk_meta.get("profile") == profile
                        and bool(meta.get("captions")) == captions
                        and meta.get("structure", "own") == structure
                        and chunk_meta.get("tokenizer") == chunk_tokenizer_name):
                    existing = {
                        rel: (sid, ch)
                        for sid, rel, ch in probe.execute("SELECT id, rel_path, content_hash FROM sources")
                    }
                    existing_dim = int(emb.get("dim") or 0)
                    in_place = True
            finally:
                probe.close()
        except Exception:
            in_place = False  # unreadable or pre-018 pack: rebuild fresh

    # Partition the directory. An unchanged file emits SOURCE_UNCHANGED only (the
    # locked rule: it subsumes its read) and is neither extracted nor embedded.
    to_build, to_build_rels, unchanged = [], [], []
    for path, rel in zip(files, rels):
        if in_place and rel in existing and existing[rel][1] == hashes[rel]:
            emit("SOURCE_UNCHANGED", rel_path=rel, content_hash=hashes[rel])
            unchanged.append(rel)
        else:
            to_build.append(path)
            to_build_rels.append(rel)
    current = set(rels)
    removed = [rel for rel in existing if rel not in current] if in_place else []

    # Extract only the new or changed files. The default extractor runs across a
    # process pool sized to the machine; an injected extractor runs serially.
    if to_build and injected_extractor is None and len(to_build) > 1 and (workers is None or workers > 1):
        n = workers or min(len(to_build), os.cpu_count() or 1)
        with ProcessPoolExecutor(max_workers=n, initializer=_worker_init, initargs=reading) as pool:
            outcomes = list(pool.map(_extract_file, [str(p) for p in to_build]))
    else:
        outcomes = [_extract_file_serial(p, extractor) for p in to_build]

    # figure numbering continues past the highest existing image so an in-place
    # rebuild never overwrites a kept figure.
    figure_n = _max_figure_number(figures_dir)

    # sources: (abs_path, rel_path, content_hash, [_Item], [_FigureRec], [(page or part, text)])
    sources: list[tuple[str, str, str, list[_Item], list[_FigureRec], list[tuple[int, str]]]] = []
    skipped = 0
    for path, rel_path, oc in zip(to_build, to_build_rels, outcomes):
        emit("SOURCE_READ", rel_path=rel_path, content_hash=oc["content_hash"], byte_count=oc["byte_count"])
        result = oc["result"]
        if result is None:
            emit("SOURCE_SKIPPED", rel_path=rel_path, reason=oc["skip"])
            skipped += 1
            continue
        emit(
            "SOURCE_EXTRACTED",
            rel_path=rel_path,
            engine=result.engine,
            element_count=result.element_count,
            table_count=result.table_count,
            figure_count=result.figure_count,
        )
        for d in result.decoratives:
            emit("FIGURE_SKIPPED", rel_path=rel_path, page=d.page, reason=d.reason)

        items: list[_Item] = []
        figure_n, recs = _handle_figures(
            result, rel_path, figures_dir, figure_n, captioner, emit, items
        )
        chunks = [] if result.passages is not None else chunk_document(
            result.markdown, target_tokens=target_tokens, overlap=overlap,
            markdown=True, tokenizer=chunk_tokenizer,
        )
        paths = title_paths(result.markdown, result.page_map, result.outline) if result.page_map else []
        last_page = result.pages[-1][0] if result.pages else None
        kept = []
        for ch in chunks:
            page = page_at(result.page_map, ch.char_start)
            if not _is_front_or_back(ch.text, path_at(paths, ch.char_start), page, last_page):
                kept.append(ch)
        tables = [
            td for td in result.tables
            if not _is_front_or_back(td.markdown, path_at(paths, _table_offset(result, td)), td.page, last_page)
        ]
        dropped = len(chunks) - len(kept) + len(result.tables) - len(tables) + result.left_out
        chunks = kept
        # Docling's headings are nearly all one level, so a paged source takes its
        # section from the title path; Markdown's own levels are real and are kept.
        parts = [] if result.pages else split_parts(result.markdown)

        def section_at(offset: int) -> str | None:
            return SECTION_SEP.join(path_at(paths, offset)) or None

        def page_section(page: int | None) -> str | None:
            if result.passages is None:
                return section_at(_page_start(result, page))
            here = [p for p in result.passages if p.page is not None and p.page <= (page or 0)]
            return SECTION_SEP.join(here[-1].headings) or None if here else None

        for it in items:  # figure descriptions, placed by their page
            it.section = page_section(it.page)
        items = [
            _Item(
                ch.text, ch.char_start, ch.char_end,
                section_at(ch.char_start) if paths else ch.section, "paragraph", None,
                page_at(result.page_map, ch.char_start),
                next((n for n, start, _ in reversed(parts) if start <= ch.char_start), None)
                if len(parts) > 1 else None,
            )
            for ch in chunks
        ] + items
        items += [
            _Item(td.markdown, 0, len(td.markdown), section_at(_table_offset(result, td)), "table", None, td.page or None)
            for td in tables
        ]
        items = [
            _Item(p.text, 0, len(p.text), SECTION_SEP.join(p.headings) or None, p.kind, None, p.page)
            for p in result.passages or []
        ] + items
        # chunk_count includes this source's figure_caption and table chunks.
        emit("SOURCE_CHUNKED", rel_path=rel_path, chunk_count=len(items), dropped_count=dropped)
        sources.append((str(path.resolve()), rel_path, oc["content_hash"], items, recs,
                        result.pages or [(n, text) for n, _, text in parts]))

    built = len(sources)
    flat: list[tuple[int, _Item]] = [
        (src_idx, it) for src_idx, (_, _, _, items, _, _) in enumerate(sources) for it in items
    ]

    # Embed only the new or changed chunks (unchanged sources keep their stored
    # vectors). The pipeline emits the batch tags; the embedder is transport.
    vectors: list[list[float]] = []
    # What is indexed is the title path and then the passage, so search can match on
    # where a passage sits as well as on what it says.
    titles = [SECTION_SEP.join(filter(None, (book_title(sources[i][1]), it.section))) for i, it in flat]
    texts = [f"{title}\n{it.text}" for title, (_, it) in zip(titles, flat)]
    for i in range(0, len(texts), BATCH_SIZE):
        batch = texts[i : i + BATCH_SIZE]
        emit("EMBED_BATCH_REQUESTED", batch_size=len(batch), model=embedder.model)
        try:
            out = embedder(batch)
            if len(out) != len(batch):
                raise ValueError(f"embedder returned {len(out)} vectors for {len(batch)} texts")
        except Exception as exc:  # embedder is injected; any failure is unrecoverable
            emit("EMBED_FAILED", reason=f"{type(exc).__name__}: {exc}", model=embedder.model)
            return complete(built, len(unchanged), len(removed), skipped, 0, 1)
        emit("EMBED_BATCH_RETURNED", batch_size=len(batch), dim=len(out[0]) if out else 0)
        vectors.extend(out)

    dim = (len(vectors[0]) if vectors else 0) or existing_dim

    # Write the pack: update in place, or rebuild fresh.
    pack_path.parent.mkdir(parents=True, exist_ok=True)
    if not in_place and pack_path.exists():
        pack_path.unlink()
    conn = connect(pack_path)
    try:
        if not in_place:
            create_schema(conn, dim=dim)
        else:
            # A changed source (present and rebuilt) or a removed one loses its rows
            # before any insert; unchanged sources are left untouched.
            for rel in set(to_build_rels) | set(removed):
                row = existing.get(rel)
                if row is not None:
                    _delete_source_rows(conn, row[0])
            for rel in removed:
                emit("SOURCE_REMOVED", rel_path=rel)

        source_ids: list[int] = []
        for abs_path, rel_path, content_hash, _, _, pages in sources:
            cur = conn.execute(
                "INSERT INTO sources (path, rel_path, content_hash) VALUES (?, ?, ?)",
                (abs_path, rel_path, content_hash),
            )
            source_ids.append(cur.lastrowid)
            conn.executemany("INSERT INTO pages (source_id, number, text) VALUES (?, ?, ?)",
                             [(cur.lastrowid, n, text) for n, text in pages])
        for (src_idx, it), title, vec in zip(flat, titles, vectors):
            cur = conn.execute(
                "INSERT INTO chunks (source_id, text, char_start, char_end, section, kind, page, title, part) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (source_ids[src_idx], it.text, it.char_start, it.char_end, it.section, it.kind,
                 it.page, title, it.part),
            )
            if it.figure is not None:
                it.figure.chunk_id = cur.lastrowid
            conn.execute(
                "INSERT INTO vec_chunks (rowid, embedding) VALUES (?, ?)",
                (cur.lastrowid, sqlite_vec.serialize_float32(vec)),
            )
        for src_idx, (_, _, _, _, recs, _) in enumerate(sources):
            for rec in recs:
                conn.execute(
                    "INSERT INTO figures (source_id, page, bbox, caption, image_path, chunk_id) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (source_ids[src_idx], rec.page, rec.bbox, rec.caption, rec.image_path, rec.chunk_id),
                )
        # External-content FTS: rebuild from the current chunks after all deletes
        # and inserts (vec0 has no rebuild; its rows were maintained explicitly).
        conn.execute("INSERT INTO fts_chunks(fts_chunks) VALUES ('rebuild')")
        for key, val in (
            ("schema_version", SCHEMA_VERSION),
            ("embedding_model", embedder.model),
            ("embedding_dim", str(dim)),
            ("vocab_version", VOCAB_VERSION),
        ):
            conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, val))
        total_sources = conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0]
        total_chunks = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        conn.commit()
    finally:
        conn.close()

    pack_json = {
        "name": pack_name,
        **({"label": label} if label else {}),
        "embedding": {"model": embedder.model, "adapter": embedder.adapter, "dim": dim},
        "chunking": {
            "strategy": "heading_aware",
            "profile": profile,
            "target_tokens": target_tokens,
            "overlap": overlap,
            "tokenizer": chunk_tokenizer_name,
        },
        "captions": captions,
        "structure": structure,
        "retrieval": {"dense_k": 30, "keyword_k": 30, "rrf_k": 60, "top_m": 8},
        "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source_count": total_sources,
        "chunk_count": total_chunks,
    }
    pack_json_path.write_text(json.dumps(pack_json, indent=2) + "\n", encoding="utf-8")
    emit("PACK_WRITTEN", source_count=total_sources, chunk_count=total_chunks)

    return complete(built, len(unchanged), len(removed), skipped, total_chunks, 2 if skipped else 0)
