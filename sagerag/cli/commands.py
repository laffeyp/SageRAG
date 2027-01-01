"""What each command does."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from sagerag.cli import display
from sagerag.document import ENCODING, Structure
from sagerag.exceptions import PageError
from sagerag.indexing.build import DEFAULT_PROFILE, BuildSettings, BuildTools, Profile, build_pack
from sagerag.indexing.corpus import CORPORA_FOLDER, fetch_corpus, load_manifest
from sagerag.inference.embedding import (
    DEFAULT_MODEL,
    Embedder,
    default_embedder,
    resolve_embedder,
)
from sagerag.inference.pruning import DEFAULT_COMPRESSOR_MODEL, Compressor, default_compressor
from sagerag.inference.reranking import DEFAULT_RERANKER_MODEL, Reranker, default_reranker
from sagerag.ingestion.checking import check, ranges
from sagerag.packs.registry import (
    PACK_DB,
    PACK_JSON,
    PACKS_FOLDER,
    REGISTRY_FILE,
    TOP,
    PackEntry,
    PackInfo,
    is_built,
    pack_dir,
    read_registry,
    write_registry,
)
from sagerag.packs.store import Page, documents, open_page, remove_source
from sagerag.retrieval.presentation import load_template
from sagerag.retrieval.search import RetrieveResult, SearchModels, SearchSettings, TraceKey, retrieve
from sagerag.signals import Emit, Tag, dump_jsonl, new_emitter

LABEL = "label"
READING = "Reading"
Y = "y"
YES = "yes"
SEARCHING = "Searching"
DENSE_LABEL = "  dense:    "
KEYWORD_LABEL = "  keyword:  "
FUSED_LABEL = "  fused:    "
RETURNED_LABEL = "  returned: "
NOTHING_LEFT_OUT = "none"

ADD_HINT = "Add one: sagerag add ~/docs --name mydocs"
SEARCH_PARTS = (DEFAULT_MODEL, DEFAULT_RERANKER_MODEL)


def _known(registry: dict[str, PackEntry]) -> str:
    return f"Packs: {', '.join(registry)}" if registry else ADD_HINT


def load_search() -> tuple[Embedder | None, Reranker | None, Exception | None]:
    """(embedder, reranker, what went wrong). No embedder means no search; without a
    reranker the passages come in the order they were found."""
    try:
        embedder = default_embedder()
    except Exception as exc:  # noqa: BLE001 - loading a model can fail in any way; it is said, not traced
        return None, None, exc
    try:
        return embedder, default_reranker(), None
    except Exception as exc:  # noqa: BLE001 - loading a model can fail in any way; search goes on without it
        return embedder, None, exc


def report(
    embedder: Embedder | None, reranker: Reranker | None, failed: Exception | None
) -> tuple[Embedder | None, Reranker | None]:
    if embedder is None:
        display.error(f"embedding model unavailable: {failed}")
    elif reranker is None and failed is not None:
        display.say(f"sagerag: reranker unavailable; results are not reranked ({failed})")
    return embedder, reranker


def start_search() -> tuple[Embedder | None, Reranker | None]:
    """The embedder and the reranker, for `query`. (None, None) when search cannot start."""
    with display.starting(*SEARCH_PARTS):
        loaded = load_search()
    return report(*loaded)


def load_compressor() -> Compressor:
    with display.starting(DEFAULT_COMPRESSOR_MODEL):
        return default_compressor()


def show(result: RetrieveResult, args: argparse.Namespace, *, template_given: bool) -> None:
    """Passages for a person on a terminal; the filled template for a pipe, and
    for a user's own template, whose text is the thing asked for."""
    if template_given or not display.on_screen():
        print("\n\n".join(result.blocks) or "(no relevant passage found in this pack)")
        return
    for pack in result.packs:
        display.show_passages(pack.pack_name, pack.rows, pager=not args.no_pager)


def _take_in(src: Path, name: str) -> str:
    """The folder pack `name` is made from, with `src` in it: `src` itself when it is a folder;
    for a file, the pack's own folder, which the file is copied into."""
    if src.is_dir():
        return str(src.resolve())
    # Document grain: add one file to the pack's folder (created if new), so
    # the unit a user adds is the unit `remove` drops.
    doc_dir = Path(CORPORA_FOLDER) / name
    doc_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, doc_dir / src.name)
    return str(doc_dir.resolve())


def _register(args: argparse.Namespace, src: Path, folder: str, label: str) -> None:
    """Write the pack's entry in the registry, made from `folder` to which `src` was added."""
    registry = read_registry()
    structure = args.structure
    # Adding a folder brings back all that was removed from the pack; adding one file, that one.
    before = registry[args.name].left_out if args.name in registry else []
    registry[args.name] = PackEntry(
        folder,
        args.profile,
        label or None,
        captions=bool(args.captions),
        structure=structure if structure != Structure.DOCLING else None,
        left_out=[d for d in before if src.is_file() and d != src.name],
    )
    write_registry(registry)


def _cmd_add(args: argparse.Namespace) -> int:
    src = Path(args.dir)
    entry = read_registry().get(args.name)
    held = entry.dir if entry else None
    wanted = Path(CORPORA_FOLDER) / args.name if src.is_file() else src
    if held and src.exists() and Path(held) != wanted.resolve():
        display.error(f"the pack {args.name} is already made from {held}", "Give this one another name.")
        return 1
    if not (src.is_file() or src.is_dir()):
        display.error(f"not a file or directory: {args.dir}")
        return 1
    abs_dir = _take_in(src, args.name)
    label = (args.label or "").strip()
    noted = {LABEL: label} if label else {}
    _register(args, src, abs_dir, label)
    em = new_emitter()
    em.emit(Tag.SOURCE_REGISTERED, name=args.name, dir_path=abs_dir, **noted)
    display.say(f"Added {args.name}: {abs_dir}\nBuild it: sagerag build {args.name}")
    if args.signals_out:
        dump_jsonl(em, args.signals_out)
    return 0


def _cmd_check(args: argparse.Namespace) -> int:
    """Say what to look at in each book before the slow step of building it."""
    if not Path(args.path).exists():
        display.error(f"not a file or directory: {args.path}")
        return 1
    with display.working(READING):
        reports = check(args.path)
    if display.on_screen():
        display.show_check(reports)
    else:
        for r in reports:
            print(
                "\t".join(
                    [
                        r.name,
                        f"{r.pages} pages",
                        f"{r.bookmarks} bookmarks",
                        f"{r.depth} levels",
                        f"index left out {ranges(r.left_out) or NOTHING_LEFT_OUT}",
                        *r.notes,
                    ]
                )
            )
    return 0


def _find_built_pack(registry: dict[str, PackEntry], name: str) -> Path | None:
    """The folder of the pack `name`; None, with the reason said, when it is unknown or not built."""
    if name not in registry:
        display.error(f"unknown pack name: {name}", _known(registry))
        return None
    folder = pack_dir(PACKS_FOLDER, name)
    if not (folder / PACK_DB).is_file():
        display.error(f"pack not built: {name}", f"Build it: sagerag build {name}")
        return None
    return folder


def _cmd_remove(args: argparse.Namespace) -> int:
    registry = read_registry()
    folder = _find_built_pack(registry, args.pack)
    if folder is None:
        return 1
    entry = registry[args.pack]
    pack_path = folder / PACK_DB
    found = {d.rel_path for d in documents(pack_path.parent)}
    if args.doc in found and not args.yes:
        display.say(
            f"This takes {args.doc} out of {args.pack}. The file itself is kept. "
            "To bring it back it has to be read again."
        )
        if not sys.stdin.isatty():
            display.error("not removed: say --yes to remove without being asked")
            return 1
        if input("Take it out? [y/N] ").strip().lower() not in (Y, YES):
            display.say("Nothing was changed.")
            return 0
    em = new_emitter()
    code = remove_source(pack_path, args.doc, em.emit)
    if code != 0:
        display.error(f"document not in pack {args.pack}: {args.doc}")
    else:
        # The file is the user's and stays where it is. A build syncs the pack to its
        # folder, so the registry says to pass this one over.
        entry.left_out = sorted({*entry.left_out, args.doc})
        write_registry(registry)
        display.say(f"Removed {args.doc} from {args.pack}. The file itself is kept.")
    if args.signals_out:
        dump_jsonl(em, args.signals_out)
    return code


def _not_in_folder(pack: Path, folder: Path) -> list[str]:
    """The documents a pack holds whose files are no longer in its folder."""
    if not is_built(pack):
        return []
    return [d.rel_path for d in documents(pack) if not (folder / d.rel_path).is_file()]


def _names_to_build(registry: dict[str, PackEntry], asked: str | None) -> list[str] | None:
    """The packs `build` is to build; None, with the reason said, when there are none."""
    if asked is not None:
        if asked not in registry:
            display.error(f"unknown pack name: {asked}", _known(registry))
            return None
        return [asked]
    if not registry:
        display.error(f"no packs registered in {REGISTRY_FILE}", ADD_HINT)
        return None
    return list(registry)


def _embedder_to_build_with(spec: str | None) -> Embedder | None:
    """The embedder `--embed` names, or the default one; None, with the reason said, when it cannot be had."""
    try:
        if spec is None:
            with display.starting(DEFAULT_MODEL):
                return resolve_embedder(None)
        return resolve_embedder(spec)
    except (ValueError, ImportError) as exc:
        display.error(f"{exc}")
        return None


def _say_what_is_gone(name: str, folder: str) -> None:
    gone = _not_in_folder(Path(PACKS_FOLDER) / name, Path(folder))
    if gone:
        display.say(
            f"{len(gone)} no longer in {folder}, and kept in {name}: {'; '.join(gone[:5])}"
            + (f"; and {len(gone) - 5} more" if len(gone) > 5 else "")
            + f"\nTo take one out: sagerag remove {name} <document>"
        )


def _build_one(name: str, entry: PackEntry, embedder: Embedder, emit: Emit) -> int:
    """Build one registered pack, showing how it goes, and return the exit code."""
    if not Path(entry.dir).is_dir():
        display.error(f"source dir missing for {name}: {entry.dir}")
        return 1
    with display.working(name) as status:
        settings = BuildSettings(
            profile=Profile(entry.profile or DEFAULT_PROFILE),
            structure=Structure(entry.structure or Structure.DOCLING),
            captions=entry.captions,
            label=entry.label,
            leave_out=frozenset(entry.left_out),
        )
        # Always the new layout: a build never writes over a pack an older version made.
        pack_path = Path(PACKS_FOLDER) / name / PACK_DB
        progress = display.BuildProgress(emit, name, status)
        code = build_pack(name, Path(entry.dir), pack_path, settings, BuildTools(embedder), progress)
    _say_what_is_gone(name, entry.dir)
    return code


def _cmd_build(args: argparse.Namespace) -> int:
    registry = read_registry()
    names = _names_to_build(registry, args.name)
    if names is None:
        return 1
    embedder = _embedder_to_build_with(args.embed)
    if embedder is None:
        return 1
    em = new_emitter()
    codes = [_build_one(name, registry[name], embedder, em.emit) for name in names]
    if args.signals_out:
        dump_jsonl(em, args.signals_out)
    if 1 in codes:
        return 1
    return 2 if 2 in codes else 0


def _cmd_packs(args: argparse.Namespace) -> int:
    """List built packs (read-only): registry.json plus each pack's pack.json."""
    registry = read_registry()
    built = 0
    rows = []
    if not registry:
        print("no packs", flush=True)
        display.say(ADD_HINT)
    for name, entry in registry.items():
        meta_path = pack_dir(PACKS_FOLDER, name) / PACK_JSON
        if not meta_path.is_file():
            rows.append((name, "", "not built", entry.label or ""))
            continue
        info = PackInfo.read(meta_path.parent)
        built += 1
        rows.append(
            (
                info.name,
                str("?" if info.chunk_count is None else info.chunk_count),
                info.built_at,
                entry.label or info.label or "",
            )
        )
    if rows and display.on_screen():
        display.show_packs([(n, c, b[:10], note) for n, c, b, note in rows])
    else:
        for name, chunks, when, note in rows:
            fields = [name, f"{chunks} chunks", f"built {when}"] if chunks else [name, when]
            print("\t".join(fields + ([note] if note else [])))
    em = new_emitter()
    em.emit(Tag.PACKS_LISTED, pack_count=built)
    if args.signals_out:
        dump_jsonl(em, args.signals_out)
    return 0


def _cmd_fetch(args: argparse.Namespace) -> int:
    """Download the free documents of corpus.json into corpora/, and verify the sha256 of all.

    Exit codes: 0 every document present or fetched with a matching hash; 2 a
    hash mismatch or a missing local-source document (reported, not fatal); 1 a
    network/IO failure or a missing manifest.
    """
    manifest_path = Path(args.manifest)
    if not manifest_path.is_file():
        display.error(f"manifest not found: {args.manifest}")
        return 1
    manifest = load_manifest(manifest_path)
    res = fetch_corpus(manifest, Path(args.corpora_dir), report=lambda s: print(s, file=sys.stderr))
    print(
        f"present {len(res.present)}  fetched {len(res.fetched)}  "
        f"mismatch {len(res.mismatch)}  missing-local {len(res.missing_local)}  "
        f"failed {len(res.failed)}"
    )
    return res.exit_code()


def _print_trace(trace: Mapping[str, Any]) -> None:
    """The last search, one list to a line."""
    print(f"query: {trace.get(TraceKey.QUERY, '')}")
    for p in trace.get(TraceKey.PACKS, []):
        print(f"pack: {p.get(TraceKey.PACK_NAME, '?')}")
        print(
            DENSE_LABEL
            + (", ".join(f"{d[TraceKey.ID]}(d={d[TraceKey.DISTANCE]:.4f})" for d in p.get(TraceKey.DENSE, [])) or "-")
        )
        print(
            KEYWORD_LABEL
            + (", ".join(f"{k[TraceKey.ID]}(bm25={k[TraceKey.BM25]:.4f})" for k in p.get(TraceKey.KEYWORD, [])) or "-")
        )
        print(
            FUSED_LABEL
            + (", ".join(f"{f[TraceKey.ID]}({f[TraceKey.SCORE]:.4f})" for f in p.get(TraceKey.FUSED, [])) or "-")
        )
        print(RETURNED_LABEL + (", ".join(str(i) for i in p.get(TraceKey.RETURNED, [])) or "-"))


def _cmd_inspect(args: argparse.Namespace) -> int:
    """Print the last retrieve trace (read-only): last_trace.json, or say none has run."""
    path = Path(args.trace_path)
    found = path.is_file()
    if not found:
        print(f"no retrieve has run yet ({args.trace_path} not found)")
    else:
        trace = json.loads(path.read_text(encoding=ENCODING))
        if display.on_screen():
            display.show_trace(trace)
        else:
            _print_trace(trace)
    em = new_emitter()
    em.emit(Tag.TRACE_READ, trace_path=str(args.trace_path), found=found)
    if args.signals_out:
        dump_jsonl(em, args.signals_out)
    return 0


def view_page(emit: Emit, directory: Path, document: str, number: int, args: argparse.Namespace) -> Page | None:
    """Show one page; return it, or None with the reason on stderr."""
    try:
        page = open_page(directory, document, number)
    except PageError as exc:
        emit(Tag.PAGE_REFUSED, reason=exc.reason, **exc.where)
        display.error(str(exc))
        return None
    emit(Tag.PAGE_OPENED, pack_name=page.pack_name, rel_path=page.rel_path, page=page.number)
    if display.on_screen():
        display.show_page(page, pager=not args.no_pager)
    else:
        print(page.text)
    return page


def _cmd_open(args: argparse.Namespace) -> int:
    """Print one page of a document in a pack, whole."""
    directory = _find_built_pack(read_registry(), args.pack)
    if directory is None:
        return 1
    em = new_emitter()
    page = view_page(em.emit, directory, args.document, args.page, args)
    if args.signals_out:
        dump_jsonl(em, args.signals_out)
    return 0 if page else 1


def _compressor_if_asked(compress: float | None) -> Compressor | None:
    """The pruner, when `--compress` asks for one and it can be had."""
    if compress is None:
        return None
    try:
        return load_compressor()
    except Exception as exc:  # noqa: BLE001 - an optional extra: its import or model load may fail in any way
        display.say(
            f"sagerag: --compress is not installed, so passages are shown whole; install "
            f"'sagerag[compress]' and run 'python -m spacy download xx_sent_ud_sm' ({exc})"
        )
        return None


def _ask_until_blank(pack: str, ask: Callable[[str], None]) -> None:
    """Ask each line of stdin, up to a blank one or its end."""
    display.say(f"querying {pack}; a blank line or Ctrl-D quits")
    for line in sys.stdin:
        question = line.strip()
        if not question:
            break
        ask(question)


def _cmd_query(args: argparse.Namespace) -> int:
    """Query one built pack and print the cited result. Talks to the pack
    directly: it runs the served path (embed, hybrid search, rerank) and prints
    the block a person reads. The runtime calls no generation model. With no
    question, it opens a read loop over the pack until a blank line or EOF.
    """
    built_at = _find_built_pack(read_registry(), args.pack)
    if built_at is None:
        return 1
    try:
        template = load_template(args.template)
    except ValueError as exc:
        display.error(f"{exc}")
        return 1
    embedder, reranker = start_search()
    if embedder is None:
        return 1
    compressor = _compressor_if_asked(args.compress)
    settings = SearchSettings(
        top=args.top or TOP, sentences=args.sentences, compress=args.compress, template=template
    )
    models = SearchModels(embedder, reranker, compressor)
    em = new_emitter()

    def run(question: str) -> None:
        with display.working(SEARCHING):
            res = retrieve([built_at], question, settings, models, emit=em.emit)
        show(res, args, template_given=args.template is not None)

    if args.question is not None:
        run(args.question)
    else:
        _ask_until_blank(args.pack, run)
    if args.signals_out:
        dump_jsonl(em, args.signals_out)
    return 0


def _cmd_serve(args: argparse.Namespace) -> int:
    from sagerag.server.app import serve  # lazy: `mcp` is needed only to serve

    # Read the template before --dir moves the process, so a relative path means
    # what it meant where the command was typed.
    try:
        template = load_template(args.template)
    except ValueError as exc:
        display.error(f"{exc}")
        return 1
    # The server reads registry.json and packs/ from the working directory. A
    # client that launches it (an MCP registration) may start it anywhere, so
    # --dir names the project directory explicitly instead of relying on cwd.
    if args.dir:
        os.chdir(args.dir)
    settings = SearchSettings(top=args.top, sentences=args.sentences, compress=args.compress, template=template)
    asyncio.run(serve(settings, args.pages, args.signals_out))
    return 0
