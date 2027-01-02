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
import sqlite3
import time
from collections.abc import Generator
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from typing import NamedTuple

from sagerag.document import SECTION_SEP, TEXT_SUFFIXES, Extractor, ExtractResult, Figure, Structure
from sagerag.indexing.figures import handle_figures, max_figure_number
from sagerag.indexing.workers import (
    Choice,
    ReadFile,
    Reading,
    default_choice,
    extract_in_pool,
    read_document,
    read_source,
    worker_count,
)
from sagerag.inference.captioning import Captioner, default_captioner
from sagerag.inference.embedding import Embedder
from sagerag.ingestion.chunking import CL100K
from sagerag.ingestion.passages import Divided, divide
from sagerag.packs.registry import (
    FIGURES_FOLDER,
    PACK_JSON,
    PREVIOUS_DB,
    PREVIOUS_JSON,
    UNFINISHED_DB,
    PackInfo,
)
from sagerag.packs.schema import SCHEMA_VERSION, MetaKey
from sagerag.packs.store import (
    IndexedSource,
    PackCounts,
    PackStore,
    StoredSource,
    book_title,
    delete_stray_pictures,
)
from sagerag.signals import VOCAB_VERSION, Emit, Tag

LABEL = "label"
UTC_TIME = "%Y-%m-%dT%H:%M:%SZ"

BATCH_SIZE = 64
CUT = 2  # how passages are cut; an unfinished pack cut another way is started again


class Profile(StrEnum):
    PROSE = "prose"
    TECHNICAL = "technical"
    CODE = "code"


# The most tokens a passage of each profile may have. It is a ceiling, since a passage is cut
# at headings first. Published tests found sizes from 256 to 1,024 tokens about equally good
# (NVIDIA, "Finding the best chunking strategy", 2025). The 200 for code has no such source.
# A pack picks its profile at `add`.
PROFILES = {
    Profile.PROSE: 400,
    Profile.TECHNICAL: 700,
    Profile.CODE: 200,
}
DEFAULT_PROFILE = Profile.TECHNICAL


@dataclass(frozen=True)
class BuildSettings:
    """How a pack is to be built."""

    profile: Profile = DEFAULT_PROFILE
    structure: Structure = Structure.DOCLING  # how a PDF is read: by Docling's structure, or by ours
    captions: bool = False  # ask a vision model to caption the figures
    label: str | None = None
    leave_out: frozenset[str] = frozenset()  # documents passed over, by path relative to the source folder
    workers: int | None = None  # None: as many as the machine's memory allows


@dataclass(frozen=True)
class BuildTools:
    """What a build works with."""

    embedder: Embedder
    extractor: Extractor | None = None  # None: Docling and the text reader, in worker processes
    captioner: Captioner | None = None  # None: the default one, when the settings ask for captions


class SourceFile(NamedTuple):
    """A file in the source folder."""

    path: Path
    rel_path: str
    content_hash: str


def build_pack(
    name: str, source_dir: Path, pack_path: Path, settings: BuildSettings, tools: BuildTools, emit: Emit
) -> int:
    """Build one pack; emit the build_run trace; return the exit code."""
    with closing(_Build(name, source_dir, pack_path, settings, tools, emit)) as build:
        return build.run()


class _Build:
    """One build of one pack: what it was asked for, the store once there is one, and what it
    has counted so far."""

    def __init__(
        self, name: str, source_dir: Path, pack_path: Path, settings: BuildSettings, tools: BuildTools, emit: Emit
    ) -> None:
        if settings.profile not in PROFILES:
            raise ValueError(f"profile must be one of {sorted(PROFILES)}, got {settings.profile!r}")
        self._started = time.monotonic()
        self._name, self._source_dir, self._pack_path = name, source_dir, pack_path
        self._settings, self._tools, self._emit = settings, tools, emit
        self._target_tokens = PROFILES[settings.profile]
        self._tokenizer = tools.embedder.chunk_tokenizer()
        self._reading: Reading = (settings.structure, tools.embedder.model, self._target_tokens)
        injected = tools.extractor
        self._choice: Choice = default_choice(*self._reading) if injected is None else lambda _: injected
        # A vision model's caption is not the book's text, so it is made only when asked
        # for. The figure and the book's own caption are kept either way.
        self._captioner = tools.captioner
        if self._captioner is None and settings.captions:
            self._captioner = default_captioner()
        # Numbering continues past the highest image there is, so a pack updated in place
        # never overwrites a figure it keeps.
        self._figure_number = max_figure_number(self._figures_folder)
        self._built = self._unchanged = self._removed = self._skipped = 0
        self._in_place = False  # whether the pack there is gets updated, or a new one takes its place
        self._recut_text = False  # whether the text files of the pack there is are to be read again
        self._dim = 0
        self._store: PackStore | None = None
        self._without_vectors: list[IndexedSource] = []  # kept back until there is a store to save them in

    def run(self) -> int:
        """Build the pack, step by step, and return the exit code."""
        self._announce()
        if not self._source_dir.is_dir():
            return self._complete(1)
        files = self._list_files()
        held = self._look_at_what_is_held()
        to_read = self._sort_out_unchanged(files, held)
        self._open_what_is_held(held)
        self._take_out_left_out(held)
        if not self._build_sources(to_read, held):
            return self._complete(1)
        if self._store is None:
            return self._complete(1)  # not one document had a passage, so there is nothing to make a pack of
        counts = self._finish(self._store)
        self._put_in_place()
        self._write_pack_json(counts)
        delete_stray_pictures(self._pack_path.parent)  # last, and only once the build has succeeded
        return self._complete(2 if self._skipped else 0, counts.passages)

    def close(self) -> None:
        if self._store is not None:
            self._store.close()

    @property
    def _tokenizer_name(self) -> str:
        return self._tokenizer.name if self._tokenizer else CL100K

    @property
    def _captions(self) -> bool:
        return self._captioner is not None

    @property
    def _recipe(self) -> str:
        """What an unfinished pack is built with. It is gone on with only by the same."""
        settings, model = self._settings, self._tools.embedder.model
        return json.dumps(
            [SCHEMA_VERSION, CUT, model, settings.profile, self._tokenizer_name, self._captions, settings.structure]
        )

    @property
    def _unfinished(self) -> Path:
        return self._pack_path.with_name(UNFINISHED_DB)

    @property
    def _pack_json(self) -> Path:
        return self._pack_path.parent / PACK_JSON

    @property
    def _figures_folder(self) -> Path:
        return self._pack_path.parent / FIGURES_FOLDER

    @property
    def _work_path(self) -> Path:
        """A pack in place is updated where it is. A new one is written beside the old."""
        return self._pack_path if self._in_place else self._unfinished

    def _announce(self) -> None:
        label = self._settings.label
        noted = {LABEL: label} if label else {}
        self._emit(Tag.BUILD_STARTED, pack_name=self._name, vocab_version=VOCAB_VERSION, **noted)

    def _complete(self, exit_code: int, chunk_count: int = 0) -> int:
        self._emit(
            Tag.BUILD_COMPLETE,
            sources_built=self._built,
            sources_unchanged=self._unchanged,
            sources_skipped=self._skipped,
            sources_removed=self._removed,
            chunk_count=chunk_count,
            elapsed_seconds=round(time.monotonic() - self._started, 4),
            exit_code=exit_code,
        )
        return exit_code

    def _list_files(self) -> list[SourceFile]:
        """The files to build from, in order, each with the hash of what is in it."""
        paths = sorted(p for p in self._source_dir.rglob("*") if p.is_file())
        named = [(p, p.relative_to(self._source_dir).as_posix()) for p in paths]
        return [SourceFile(p, rel, read_source(p)[1]) for p, rel in named if rel not in self._settings.leave_out]

    def _look_at_what_is_held(self) -> dict[str, StoredSource]:
        """The sources this build can go on from: those of the pack there is, if it can be
        updated in place, or else those of an unfinished one. Settles which, and the dimension."""
        in_pack = self._sources_in_pack()
        if in_pack is not None:
            held, self._dim, self._recut_text = in_pack
            self._in_place = True
            return held
        if not self._unfinished.exists():
            return {}
        held, self._dim = self._sources_in_unfinished()
        if not held:
            self._unfinished.unlink()
        return held

    def _sources_in_pack(self) -> tuple[dict[str, StoredSource], int, bool] | None:
        """The built pack's sources and dimension, and whether an earlier version cut its text files; None when
        it has to be built again.

        It is updated in place only when the same embedding model, chunking profile, tokenizer,
        captions and structure built it at the same schema: vectors from two models must never
        mix, and a changed profile must re-chunk every source, whose content hashes are
        unchanged."""
        if not (self._pack_path.exists() and self._pack_json.is_file()):
            return None
        try:
            info = PackInfo.read(self._pack_path.parent)
            with PackStore.open(self._pack_path) as store:
                if (
                    info.embedding_model != self._tools.embedder.model
                    or store.meta().get(MetaKey.SCHEMA_VERSION) != SCHEMA_VERSION
                    or info.profile != self._settings.profile
                    or info.captions != self._captions
                    or info.structure != self._settings.structure
                    or info.tokenizer != self._tokenizer_name
                ):
                    return None
                return store.sources(), int(info.embedding_dim or 0), info.overlap is not None
        except Exception:  # noqa: BLE001 - a pack.db or pack.json that cannot be read, in any way, is built again
            return None

    def _sources_in_unfinished(self) -> tuple[dict[str, StoredSource], int]:
        """The sources saved in the unfinished pack, and its vectors' dimension; none when it
        was built with other settings or cannot be read."""
        try:
            with PackStore.open(self._unfinished) as store:
                meta = store.meta()
                if meta.get(MetaKey.RECIPE) != self._recipe:
                    return {}, 0
                return store.sources(), int(meta[MetaKey.EMBEDDING_DIM])
        except (sqlite3.Error, KeyError, ValueError):
            return {}, 0

    def _sort_out_unchanged(self, files: list[SourceFile], held: dict[str, StoredSource]) -> list[SourceFile]:
        """The files to read: the new and changed ones, and the text files of a pack that
        records an overlap, which an earlier version cut. Each of the others is signalled here and
        is neither extracted nor embedded: SOURCE_UNCHANGED subsumes its read."""
        to_read = []
        for file in files:
            old = held.get(file.rel_path)
            recut = self._recut_text and file.path.suffix.lower() in TEXT_SUFFIXES
            if old is not None and old.content_hash == file.content_hash and not recut:
                self._emit(Tag.SOURCE_UNCHANGED, rel_path=file.rel_path, content_hash=file.content_hash)
                self._unchanged += 1
            else:
                to_read.append(file)
        return to_read

    def _open_what_is_held(self, held: dict[str, StoredSource]) -> None:
        if self._in_place or held:
            self._store = PackStore.open_to_update(self._work_path)

    def _take_out_left_out(self, held: dict[str, StoredSource]) -> None:
        """Drop the sources the settings leave out. A document that is only gone from the folder
        stays in the pack: the folder may be on a drive that is not plugged in."""
        left_out = [rel for rel in held if rel in self._settings.leave_out]
        if self._store is not None:
            self._store.remove([held[rel].id for rel in left_out])
        for rel in left_out:
            self._emit(Tag.SOURCE_REMOVED, rel_path=rel)
        self._removed = len(left_out)

    def _build_sources(self, files: list[SourceFile], held: dict[str, StoredSource]) -> bool:
        """Read, divide, embed and save each file, one in memory at a time. False when embedding
        failed, which stops the build; the workers are ended however it stops."""
        with closing(self._read(files)) as outcomes:
            for i, read in outcomes:
                if not self._build_source(files[i], read, held.get(files[i].rel_path)):
                    return False
        return True

    def _build_source(self, file: SourceFile, read: ReadFile, old: StoredSource | None) -> bool:
        """Take one file from what was read of it to its rows in the pack."""
        result = self._accept(file.rel_path, read)
        if result is None:
            return True  # what the pack held of it before, if anything, is kept
        divided, figures = self._divide(file.rel_path, result)
        # What is indexed is the title path and then the passage, so search can match on
        # where a passage sits as well as on what it says.
        titles = [SECTION_SEP.join(filter(None, (book_title(file.rel_path), p.section))) for p in divided.passages]
        vectors = self._embed([f"{title}\n{p.text}" for title, p in zip(titles, divided.passages)])
        if vectors is None:
            return False
        source = IndexedSource(
            str(file.path.resolve()),
            file.rel_path,
            read.content_hash,
            divided.pages,
            divided.passages,
            titles,
            vectors,
            figures,
        )
        self._save(source, replaces=old.id if old else None)
        return True

    def _read(self, files: list[SourceFile]) -> Generator[tuple[int, ReadFile], None, None]:
        """(index in `files`, what came of reading it), each file as the build is ready for it.
        The default extractor runs in a pool of processes; an injected one runs here, in file
        order."""
        paths = [file.path for file in files]
        workers = min(self._settings.workers or worker_count(), len(paths))
        if self._tools.extractor is None and workers > 1:
            return extract_in_pool(paths, self._reading, workers)
        return ((i, read_document(path, self._choice)) for i, path in enumerate(paths))

    def _accept(self, rel_path: str, read: ReadFile) -> ExtractResult | None:
        """Signal what was read of a file; return its content, or None when it was skipped."""
        self._emit(Tag.SOURCE_READ, rel_path=rel_path, content_hash=read.content_hash, byte_count=read.byte_count)
        result = read.result
        if result is None:
            self._emit(Tag.SOURCE_SKIPPED, rel_path=rel_path, reason=read.skipped)
            self._skipped += 1
            return None
        self._emit(
            Tag.SOURCE_EXTRACTED,
            rel_path=rel_path,
            engine=result.engine,
            element_count=result.element_count,
            table_count=result.table_count,
            figure_count=result.figure_count,
        )
        for d in result.decoratives:
            self._emit(Tag.FIGURE_SKIPPED, rel_path=rel_path, page=d.page, reason=d.reason)
        return result

    def _divide(self, rel_path: str, result: ExtractResult) -> tuple[Divided, list[Figure]]:
        """Store the figures of a document, and divide it into passages."""
        self._figure_number, figures, captions = handle_figures(
            result,
            rel_path,
            self._figures_folder,
            self._figure_number,
            self._captioner,
            self._emit,
        )
        divided = divide(result, captions, target_tokens=self._target_tokens, tokenizer=self._tokenizer)
        # chunk_count includes this source's figure_caption and table chunks.
        self._emit(
            Tag.SOURCE_CHUNKED, rel_path=rel_path, chunk_count=len(divided.passages), dropped_count=divided.left_out
        )
        self._built += 1
        return divided, figures

    def _embed(self, texts: list[str]) -> list[list[float]] | None:
        """A vector for each text, asked for in batches; None when the embedder failed."""
        embedder = self._tools.embedder
        vectors: list[list[float]] = []
        for at in range(0, len(texts), BATCH_SIZE):
            batch = texts[at : at + BATCH_SIZE]
            self._emit(Tag.EMBED_BATCH_REQUESTED, batch_size=len(batch), model=embedder.model)
            try:
                out = embedder(batch)
                if len(out) != len(batch):
                    raise ValueError(f"embedder returned {len(out)} vectors for {len(batch)} texts")
            except Exception as exc:  # noqa: BLE001 - embedder is injected; any failure is unrecoverable
                self._emit(Tag.EMBED_FAILED, reason=f"{type(exc).__name__}: {exc}", model=embedder.model)
                return None
            self._emit(Tag.EMBED_BATCH_RETURNED, batch_size=len(batch), dim=len(out[0]) if out else 0)
            vectors.extend(out)
        return vectors

    def _save(self, source: IndexedSource, *, replaces: int | None) -> None:
        """Save one source, all of its rows or none of them. The first vector sets the pack's
        dimension, so a source that has none before there is a store is kept back."""
        if self._store is None:
            if not source.vectors:
                self._without_vectors.append(source)
                return
            self._dim = len(source.vectors[0])
            self._store = PackStore.create(self._work_path, self._dim, self._recipe)
        self._store.save(source, replaces=replaces)

    def _finish(self, store: PackStore) -> PackCounts:
        """Save what was kept back, mark the pack as whole, close it, and count what it holds."""
        with store:
            for source in self._without_vectors:
                store.save(source)
            store.finish(
                {
                    MetaKey.SCHEMA_VERSION: SCHEMA_VERSION,
                    MetaKey.EMBEDDING_MODEL: self._tools.embedder.model,
                    MetaKey.EMBEDDING_DIM: str(self._dim),
                    MetaKey.VOCAB_VERSION: VOCAB_VERSION,
                }
            )
            return store.counts()

    def _put_in_place(self) -> None:
        """Put a new pack where the old one was, keeping the old one in case it is wanted back."""
        if self._in_place:
            self._unfinished.unlink(missing_ok=True)  # left by a stopped build with settings since given up
            return
        for made, kept_as in ((self._pack_path, PREVIOUS_DB), (self._pack_json, PREVIOUS_JSON)):
            if made.exists():
                os.replace(made, made.with_name(kept_as))
        os.replace(self._work_path, self._pack_path)

    def _write_pack_json(self, counts: PackCounts) -> None:
        settings, embedder = self._settings, self._tools.embedder
        PackInfo(
            name=self._name,
            embedding_model=embedder.model,
            embedding_adapter=embedder.adapter,
            embedding_dim=self._dim,
            profile=settings.profile,
            target_tokens=self._target_tokens,
            tokenizer=self._tokenizer_name,
            label=settings.label,
            captions=self._captions,
            structure=settings.structure,
            built_at=datetime.now(timezone.utc).strftime(UTC_TIME),
            source_count=counts.sources,
            chunk_count=counts.passages,
        ).write(self._pack_path.parent)
        self._emit(Tag.PACK_WRITTEN, source_count=counts.sources, chunk_count=counts.passages)
