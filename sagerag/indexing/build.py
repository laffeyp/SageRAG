"""Building a pack from a folder of documents.

Each source is saved when it is done, in a transaction of its own, so memory does not grow
with the pack and a stopped build loses only the sources in hand. A new pack is written to
`pack.building.db` and takes the old one's place when it is whole; until then the old one can
be searched, and the next build with the same settings goes on from the unfinished file.

The exit code is 0 for a clean build, 2 when a file was skipped, and 1 when the build could
not go on: the folder is missing, or embedding failed.
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from sagerag.indexing.figures import _handle_figures, _max_figure_number
from sagerag.indexing.workers import (
    _extract_file_serial,
    _extract_in_pool,
    _read_source,
    _worker_count,
)
from sagerag.inference.captioning import Captioner, default_captioner
from sagerag.inference.embedding import Embedder
from sagerag.ingestion.chunking import SECTION_SEP, chunk_document
from sagerag.ingestion.document import Extractor, page_at
from sagerag.ingestion.reader import default_extractor
from sagerag.ingestion.text import split_parts
from sagerag.ingestion.titles import (
    _is_front_or_back,
    _page_start,
    _table_offset,
    path_at,
    title_paths,
)
from sagerag.packs.schema import SCHEMA_VERSION, connect
from sagerag.packs.store import (
    _delete_source_rows,
    _Item,
    _new_pack,
    _save_source,
    _unfinished_sources,
    _unindex,
    book_title,
)
from sagerag.signals import VOCAB_VERSION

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
    leave_out=(),
) -> int:
    """Build one pack; emit the build_run trace; return the exit code. `leave_out` names
    documents, by path relative to `source_dir`, that are passed over."""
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
    # How a PDF is read: by Docling's structure, or by ours.
    reading = (structure, embedder.model, target_tokens)
    extractor = extractor or default_extractor(*reading)
    # A vision model's caption is not the book's text, so it is made only when asked
    # for. The figure and the book's own caption are kept either way.
    if captioner is None and captions:
        captioner = default_captioner()
    captions = captioner is not None
    figures_dir = pack_path.parent / "figures"
    figure_n = 0

    emit("BUILD_STARTED", pack_name=pack_name, vocab_version=VOCAB_VERSION, **({"label": label} if label else {}))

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

    files = sorted(
        p for p in source_dir.rglob("*") if p.is_file() and p.relative_to(source_dir).as_posix() not in leave_out
    )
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
                if (
                    emb.get("model") == embedder.model
                    and marker.get("schema_version") == SCHEMA_VERSION
                    and chunk_meta.get("profile") == profile
                    and bool(meta.get("captions")) == captions
                    and meta.get("structure", "own") == structure
                    and chunk_meta.get("tokenizer") == chunk_tokenizer_name
                ):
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

    # What an unfinished pack was built with. It is gone on with only by the same.
    recipe = json.dumps([SCHEMA_VERSION, embedder.model, profile, chunk_tokenizer_name, captions, structure])
    unfinished = pack_path.with_name("pack.building.db")
    if not in_place and unfinished.exists():
        existing, existing_dim = _unfinished_sources(unfinished, recipe)
        if not existing:
            unfinished.unlink()

    # Partition the directory. An unchanged file emits SOURCE_UNCHANGED only (the
    # locked rule: it subsumes its read) and is neither extracted nor embedded.
    to_build, to_build_rels, unchanged = [], [], []
    for path, rel in zip(files, rels):
        if rel in existing and existing[rel][1] == hashes[rel]:
            emit("SOURCE_UNCHANGED", rel_path=rel, content_hash=hashes[rel])
            unchanged.append(rel)
        else:
            to_build.append(path)
            to_build_rels.append(rel)
    # A document that is no longer in the folder stays in the pack: the folder may be on a
    # drive that is not plugged in. Only one the caller leaves out is dropped.
    removed = [rel for rel in existing if rel in leave_out]

    # A pack in place is updated where it is. A new one is written beside the old and takes
    # its place when it is whole; one left unfinished by a stopped build is gone on with.
    work_path = pack_path if in_place else unfinished
    conn = connect(work_path) if in_place or existing else None
    if conn is not None:
        conn.execute("CREATE INDEX IF NOT EXISTS chunks_source ON chunks(source_id)")
        for rel in removed:
            _unindex(conn, existing[rel][0])
            _delete_source_rows(conn, existing[rel][0])
        conn.commit()
        for rel in removed:
            emit("SOURCE_REMOVED", rel_path=rel)

    # Extract only the new or changed files, each as the build is ready for it. The default
    # extractor runs in a pool of processes; an injected extractor runs here, in file order.
    n_workers = min(workers or _worker_count(), len(to_build))
    if injected_extractor is None and n_workers > 1:
        outcomes = _extract_in_pool(to_build, reading, n_workers)
    else:
        outcomes = ((i, _extract_file_serial(p, extractor)) for i, p in enumerate(to_build))

    # figure numbering continues past the highest existing image so an in-place
    # rebuild never overwrites a kept figure.
    figure_n = _max_figure_number(figures_dir)

    built = skipped = 0
    dim = existing_dim
    empty: list[tuple] = []
    for i, oc in outcomes:
        path, rel_path = to_build[i], to_build_rels[i]
        old_id = existing[rel_path][0] if rel_path in existing else None
        emit("SOURCE_READ", rel_path=rel_path, content_hash=oc["content_hash"], byte_count=oc["byte_count"])
        result = oc["result"]
        if result is None:
            emit("SOURCE_SKIPPED", rel_path=rel_path, reason=oc["skip"])
            skipped += 1
            continue  # what the pack held of it before, if anything, is kept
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
        figure_n, recs = _handle_figures(result, rel_path, figures_dir, figure_n, captioner, emit, items)
        chunks = (
            []
            if result.passages is not None
            else chunk_document(
                result.markdown,
                target_tokens=target_tokens,
                overlap=overlap,
                markdown=True,
                tokenizer=chunk_tokenizer,
            )
        )
        paths = title_paths(result.markdown, result.page_map, result.outline) if result.page_map else []
        last_page = result.pages[-1][0] if result.pages else None
        kept = []
        for ch in chunks:
            page = page_at(result.page_map, ch.char_start)
            if not _is_front_or_back(ch.text, path_at(paths, ch.char_start), page, last_page):
                kept.append(ch)
        tables = [
            td
            for td in result.tables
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
                ch.text,
                ch.char_start,
                ch.char_end,
                section_at(ch.char_start) if paths else ch.section,
                "paragraph",
                None,
                page_at(result.page_map, ch.char_start),
                next((n for n, start, _ in reversed(parts) if start <= ch.char_start), None)
                if len(parts) > 1
                else None,
            )
            for ch in chunks
        ] + items
        items += [
            _Item(
                td.markdown, 0, len(td.markdown), section_at(_table_offset(result, td)), "table", None, td.page or None
            )
            for td in tables
        ]
        items = [
            _Item(p.text, 0, len(p.text), SECTION_SEP.join(p.headings) or None, p.kind, None, p.page)
            for p in result.passages or []
        ] + items
        # chunk_count includes this source's figure_caption and table chunks.
        emit("SOURCE_CHUNKED", rel_path=rel_path, chunk_count=len(items), dropped_count=dropped)
        built += 1

        # What is indexed is the title path and then the passage, so search can match on
        # where a passage sits as well as on what it says. The pipeline emits the batch
        # tags; the embedder is transport.
        titles = [SECTION_SEP.join(filter(None, (book_title(rel_path), it.section))) for it in items]
        vectors: list[list[float]] = []
        for at in range(0, len(items), BATCH_SIZE):
            batch = [f"{t}\n{it.text}" for t, it in zip(titles[at : at + BATCH_SIZE], items[at : at + BATCH_SIZE])]
            emit("EMBED_BATCH_REQUESTED", batch_size=len(batch), model=embedder.model)
            try:
                out = embedder(batch)
                if len(out) != len(batch):
                    raise ValueError(f"embedder returned {len(out)} vectors for {len(batch)} texts")
            except Exception as exc:  # embedder is injected; any failure is unrecoverable
                emit("EMBED_FAILED", reason=f"{type(exc).__name__}: {exc}", model=embedder.model)
                outcomes.close()
                if conn is not None:
                    conn.close()
                return complete(built, len(unchanged), len(removed), skipped, 0, 1)
            emit("EMBED_BATCH_RETURNED", batch_size=len(batch), dim=len(out[0]) if out else 0)
            vectors.extend(out)

        # Save the book: all of its rows or none of them.
        rows = (
            (str(path.resolve()), rel_path, oc["content_hash"]),
            result.pages or [(n, text) for n, _, text in parts],
            items,
            titles,
            vectors,
            recs,
        )
        if conn is None and not vectors:
            empty.append(rows)  # the first vector sets the pack's dimension, and there is none yet
            continue
        if conn is None:
            dim = len(vectors[0])
            conn = _new_pack(work_path, dim, recipe)
        if old_id is not None:
            _unindex(conn, old_id)
            _delete_source_rows(conn, old_id)
        _save_source(conn, *rows)
        conn.commit()

    if conn is None:
        conn = _new_pack(work_path, dim, recipe)
    try:
        for rows in empty:
            _save_source(conn, *rows)
        conn.execute("INSERT INTO fts_chunks(fts_chunks) VALUES ('optimize')")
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
    if in_place:
        unfinished.unlink(missing_ok=True)  # left by a stopped build with settings since given up
    else:
        for made in (pack_path, pack_json_path):  # the pack as it was, in case it is wanted back
            if made.exists():
                os.replace(made, made.with_name(f"pack.previous{made.suffix}"))
        os.replace(work_path, pack_path)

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
