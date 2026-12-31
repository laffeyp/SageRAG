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
from dataclasses import replace
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from typing import NamedTuple

from sagerag.document import SECTION_SEP, Extractor, Structure, page_at
from sagerag.indexing.figures import _handle_figures, _max_figure_number
from sagerag.indexing.workers import (
    _extract_in_pool,
    _read_document,
    _read_source,
    _worker_count,
)
from sagerag.inference.captioning import Captioner, default_captioner
from sagerag.inference.embedding import Embedder
from sagerag.ingestion.chunking import CL100K, chunk_document
from sagerag.ingestion.reader import default_extractor
from sagerag.ingestion.text import split_parts
from sagerag.ingestion.titles import (
    _is_front_or_back,
    _page_start,
    _table_offset,
    path_at,
    title_paths,
)
from sagerag.packs.registry import FIGURES_FOLDER, PACK_JSON, UNFINISHED_DB, PackInfo
from sagerag.packs.schema import SCHEMA_VERSION, MetaKey, connect
from sagerag.packs.store import (
    _delete_source_rows,
    _new_pack,
    _save_source,
    _unfinished_sources,
    _unindex,
    book_title,
)
from sagerag.signals import VOCAB_VERSION, Tag

LABEL = "label"
UTC_TIME = "%Y-%m-%dT%H:%M:%SZ"

BATCH_SIZE = 64


# Chunking parameters by content profile, from published defaults. `target` is the per-chunk token budget,
# `overlap` the fraction carried between chunks. A pack picks its profile at
# `add`; the profile replaces the single fixed budget.
class Profile(StrEnum):
    PROSE = "prose"
    TECHNICAL = "technical"
    CODE = "code"


class Budget(NamedTuple):
    target: int
    overlap: float


PROFILES = {
    Profile.PROSE: Budget(400, 0.15),
    Profile.TECHNICAL: Budget(700, 0.15),
    Profile.CODE: Budget(200, 0.0),
}
DEFAULT_PROFILE = Profile.TECHNICAL


def build_pack(
    *,
    pack_name: str,
    source_dir,
    pack_path,
    emit,
    embedder: Embedder,
    profile: Profile = DEFAULT_PROFILE,
    label: str | None = None,
    extractor: Extractor | None = None,
    captioner: Captioner | None = None,
    captions: bool = False,
    structure: Structure = Structure.DOCLING,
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
    target_tokens, overlap = PROFILES[profile]
    chunk_tokenizer = embedder.chunk_tokenizer()
    chunk_tokenizer_name = chunk_tokenizer.name if chunk_tokenizer else CL100K
    injected_extractor = extractor
    # How a PDF is read: by Docling's structure, or by ours.
    reading = (structure, embedder.model, target_tokens)
    extractor = extractor or default_extractor(*reading)
    # A vision model's caption is not the book's text, so it is made only when asked
    # for. The figure and the book's own caption are kept either way.
    if captioner is None and captions:
        captioner = default_captioner()
    captions = captioner is not None
    figures_dir = pack_path.parent / FIGURES_FOLDER
    figure_n = 0

    emit(Tag.BUILD_STARTED, pack_name=pack_name, vocab_version=VOCAB_VERSION, **({LABEL: label} if label else {}))

    def complete(built, unchanged, removed, skipped, chunk_count, exit_code) -> int:
        emit(
            Tag.BUILD_COMPLETE,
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
    pack_json_path = pack_path.parent / PACK_JSON

    # Reuse an existing pack.db in place only when the same embedding model and
    # the same chunking profile and tokenizer built it at the same schema (the
    # meta marker); otherwise rebuild fresh -- vectors from two models must never
    # mix, and a changed profile must re-chunk every source (a content hash is
    # unchanged across a profile change, so an incremental skip would keep the old
    # chunks).
    existing: dict[str, tuple[int, str]] = {}  # rel_path -> (source_id, content_hash)
    in_place = False
    existing_dim = 0
    if pack_path.exists() and pack_json_path.is_file():
        try:
            info = PackInfo.read(pack_path.parent)
            probe = connect(pack_path)
            try:
                marker = dict(probe.execute("SELECT key, value FROM meta").fetchall())
                if (
                    info.embedding_model == embedder.model
                    and marker.get(MetaKey.SCHEMA_VERSION) == SCHEMA_VERSION
                    and info.profile == profile
                    and info.captions == captions
                    and info.structure == structure
                    and info.tokenizer == chunk_tokenizer_name
                ):
                    existing = {
                        rel: (sid, ch)
                        for sid, rel, ch in probe.execute("SELECT id, rel_path, content_hash FROM sources")
                    }
                    existing_dim = int(info.embedding_dim or 0)
                    in_place = True
            finally:
                probe.close()
        except Exception:
            in_place = False  # unreadable or pre-018 pack: rebuild fresh

    # What an unfinished pack was built with. It is gone on with only by the same.
    recipe = json.dumps([SCHEMA_VERSION, embedder.model, profile, chunk_tokenizer_name, captions, structure])
    unfinished = pack_path.with_name(UNFINISHED_DB)
    if not in_place and unfinished.exists():
        existing, existing_dim = _unfinished_sources(unfinished, recipe)
        if not existing:
            unfinished.unlink()

    # Partition the directory. An unchanged file emits SOURCE_UNCHANGED only (the
    # locked rule: it subsumes its read) and is neither extracted nor embedded.
    to_build, to_build_rels, unchanged = [], [], []
    for path, rel in zip(files, rels):
        if rel in existing and existing[rel][1] == hashes[rel]:
            emit(Tag.SOURCE_UNCHANGED, rel_path=rel, content_hash=hashes[rel])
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
            emit(Tag.SOURCE_REMOVED, rel_path=rel)

    # Extract only the new or changed files, each as the build is ready for it. The default
    # extractor runs in a pool of processes; an injected extractor runs here, in file order.
    n_workers = min(workers or _worker_count(), len(to_build))
    if injected_extractor is None and n_workers > 1:
        outcomes = _extract_in_pool(to_build, reading, n_workers)
    else:
        outcomes = ((i, _read_document(p, extractor)) for i, p in enumerate(to_build))

    # figure numbering continues past the highest existing image so an in-place
    # rebuild never overwrites a kept figure.
    figure_n = _max_figure_number(figures_dir)

    built = skipped = 0
    dim = existing_dim
    empty: list[tuple] = []
    for i, read in outcomes:
        path, rel_path = to_build[i], to_build_rels[i]
        old_id = existing[rel_path][0] if rel_path in existing else None
        emit(Tag.SOURCE_READ, rel_path=rel_path, content_hash=read.content_hash, byte_count=read.byte_count)
        result = read.result
        if result is None:
            emit(Tag.SOURCE_SKIPPED, rel_path=rel_path, reason=read.skipped)
            skipped += 1
            continue  # what the pack held of it before, if anything, is kept
        emit(
            Tag.SOURCE_EXTRACTED,
            rel_path=rel_path,
            engine=result.engine,
            element_count=result.element_count,
            table_count=result.table_count,
            figure_count=result.figure_count,
        )
        for d in result.decoratives:
            emit(Tag.FIGURE_SKIPPED, rel_path=rel_path, page=d.page, reason=d.reason)

        figure_n, figures, captioned = _handle_figures(result, rel_path, figures_dir, figure_n, captioner, emit)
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
            if not _is_front_or_back(td.text, path_at(paths, _table_offset(result, td)), td.page, last_page)
        ]
        dropped = len(chunks) - len(kept) + len(result.tables) - len(tables) + result.left_out
        chunks = kept
        # Docling's headings are nearly all one level, so a paged source takes its
        # section from the title path; Markdown's own levels are real and are kept.
        parts = [] if result.pages else split_parts(result.markdown)

        def headings_of_page(page: int | None) -> tuple[str, ...]:
            if result.passages is None:
                return path_at(paths, _page_start(result, page))
            here = [p for p in result.passages if p.page is not None and p.page <= (page or 0)]
            return here[-1].headings if here else ()

        passages = [
            *(result.passages or []),
            *(
                replace(
                    ch,
                    headings=path_at(paths, ch.char_start) if paths else ch.headings,
                    page=page_at(result.page_map, ch.char_start),
                    part=next((n for n, start, _ in reversed(parts) if start <= ch.char_start), None)
                    if len(parts) > 1
                    else None,
                )
                for ch in chunks
            ),
            *(replace(p, headings=headings_of_page(p.page)) for p in captioned),
            *(replace(td, headings=path_at(paths, _table_offset(result, td))) for td in tables),
        ]
        # chunk_count includes this source's figure_caption and table chunks.
        emit(Tag.SOURCE_CHUNKED, rel_path=rel_path, chunk_count=len(passages), dropped_count=dropped)
        built += 1

        # What is indexed is the title path and then the passage, so search can match on
        # where a passage sits as well as on what it says. The pipeline emits the batch
        # tags; the embedder is transport.
        titles = [SECTION_SEP.join(filter(None, (book_title(rel_path), p.section))) for p in passages]
        vectors: list[list[float]] = []
        for at in range(0, len(passages), BATCH_SIZE):
            batch = [f"{t}\n{p.text}" for t, p in zip(titles[at : at + BATCH_SIZE], passages[at : at + BATCH_SIZE])]
            emit(Tag.EMBED_BATCH_REQUESTED, batch_size=len(batch), model=embedder.model)
            try:
                out = embedder(batch)
                if len(out) != len(batch):
                    raise ValueError(f"embedder returned {len(out)} vectors for {len(batch)} texts")
            except Exception as exc:  # embedder is injected; any failure is unrecoverable
                emit(Tag.EMBED_FAILED, reason=f"{type(exc).__name__}: {exc}", model=embedder.model)
                outcomes.close()
                if conn is not None:
                    conn.close()
                return complete(built, len(unchanged), len(removed), skipped, 0, 1)
            emit(Tag.EMBED_BATCH_RETURNED, batch_size=len(batch), dim=len(out[0]) if out else 0)
            vectors.extend(out)

        # Save the book: all of its rows or none of them.
        rows = (
            (str(path.resolve()), rel_path, read.content_hash),
            result.pages or [(n, text) for n, _, text in parts],
            passages,
            titles,
            vectors,
            figures,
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
            (MetaKey.SCHEMA_VERSION, SCHEMA_VERSION),
            (MetaKey.EMBEDDING_MODEL, embedder.model),
            (MetaKey.EMBEDDING_DIM, str(dim)),
            (MetaKey.VOCAB_VERSION, VOCAB_VERSION),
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

    PackInfo(
        name=pack_name,
        embedding_model=embedder.model,
        embedding_adapter=embedder.adapter,
        embedding_dim=dim,
        profile=profile,
        target_tokens=target_tokens,
        overlap=overlap,
        tokenizer=chunk_tokenizer_name,
        label=label,
        captions=captions,
        structure=structure,
        built_at=datetime.now(timezone.utc).strftime(UTC_TIME),
        source_count=total_sources,
        chunk_count=total_chunks,
    ).write(pack_path.parent)
    emit(Tag.PACK_WRITTEN, source_count=total_sources, chunk_count=total_chunks)

    return complete(built, len(unchanged), len(removed), skipped, total_chunks, 2 if skipped else 0)
