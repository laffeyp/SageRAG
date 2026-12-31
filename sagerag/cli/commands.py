"""What each command does."""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

from sagerag.cli import display
from sagerag.exceptions import PageError
from sagerag.indexing.build import DEFAULT_PROFILE, build_pack
from sagerag.indexing.corpus import fetch_corpus, load_manifest
from sagerag.inference.embedding import (
    DEFAULT_MODEL,
    default_embedder,
    resolve_embedder,
)
from sagerag.inference.reranking import DEFAULT_RERANKER_MODEL
from sagerag.ingestion.document import STRUCTURES
from sagerag.packs.registry import (
    REGISTRY_FILE,
    _read_registry,
    _write_registry,
    is_built,
    pack_dir,
)
from sagerag.packs.store import documents, open_page, remove_source
from sagerag.retrieval.presentation import load_template
from sagerag.signals import dump_jsonl, new_emitter

DEFAULT_TOP = 8
ADD_HINT = "Add one: sagerag add ~/docs --name mydocs"


def _known(registry: dict) -> str:
    return f"Packs: {', '.join(registry)}" if registry else ADD_HINT


SEARCH_PARTS = (DEFAULT_MODEL, DEFAULT_RERANKER_MODEL)


def _load_search():
    """(embedder, reranker, what went wrong). No embedder means no search; without a
    reranker the passages come in the order they were found."""
    try:
        embedder = default_embedder()
    except Exception as exc:  # noqa: BLE001 - surface a clean error, not a stack trace
        return None, None, exc
    try:
        from sagerag.inference.reranking import default_reranker

        return embedder, default_reranker(), None
    except Exception as exc:  # noqa: BLE001
        return embedder, None, exc


def _report(embedder, reranker, failed):
    if embedder is None:
        display.error(f"embedding model unavailable: {failed}")
    elif reranker is None and failed is not None:
        display.say(f"sagerag: reranker unavailable; results are not reranked ({failed})")
    return embedder, reranker


def _start_search():
    """The embedder and the reranker, for `query`. (None, None) when search cannot start."""
    with display.starting(*SEARCH_PARTS):
        loaded = _load_search()
    return _report(*loaded)


def _load_compressor():
    from sagerag.inference.pruning import DEFAULT_COMPRESSOR_MODEL, default_compressor

    with display.starting(DEFAULT_COMPRESSOR_MODEL):
        return default_compressor()


def _show(result, args, template_given: bool) -> None:
    """Passages for a person on a terminal; the filled template for a pipe, and
    for a user's own template, whose text is the thing asked for."""
    if template_given or not display.on_screen():
        print("\n\n".join(result.blocks) or "(no relevant passage found in this pack)")
        return
    for pack in result.packs:
        display.show_passages(pack.pack_name, pack.rows, pager=not getattr(args, "no_pager", False))


def _cmd_add(args) -> int:
    src = Path(args.dir)
    held = _read_registry().get(args.name, {}).get("dir")
    wanted = Path("corpora") / args.name if src.is_file() else src
    if held and src.exists() and Path(held) != wanted.resolve():
        display.error(f"the pack {args.name} is already made from {held}", "Give this one another name.")
        return 1
    if src.is_file():
        # Document grain: add one file to the pack's folder (created if new), so
        # the unit a user adds is the unit `remove` drops.
        doc_dir = Path("corpora") / args.name
        doc_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, doc_dir / src.name)
        abs_dir = str(doc_dir.resolve())
    elif src.is_dir():
        abs_dir = str(src.resolve())
    else:
        display.error(f"not a file or directory: {args.dir}")
        return 1
    label = (getattr(args, "label", None) or "").strip()
    noted = {"label": label} if label else {}
    registry = _read_registry()
    entry = {"dir": abs_dir, "profile": args.profile, **noted}
    if getattr(args, "captions", False):
        entry["captions"] = True
    if getattr(args, "structure", None) not in (None, STRUCTURES[0]):
        entry["structure"] = args.structure
    # Adding a folder brings back all that was removed from the pack; adding one file, that one.
    left_out = [d for d in registry.get(args.name, {}).get("left_out", []) if src.is_file() and d != src.name]
    if left_out:
        entry["left_out"] = left_out
    registry[args.name] = entry
    _write_registry(registry)
    em = new_emitter()
    em.emit("SOURCE_REGISTERED", name=args.name, dir_path=abs_dir, **noted)
    display.say(f"Added {args.name}: {abs_dir}\nBuild it: sagerag build {args.name}")
    if args.signals_out:
        dump_jsonl(em, args.signals_out)
    return 0


def _cmd_check(args) -> int:
    """Say what to look at in each book before the slow step of building it."""
    from sagerag.ingestion.checking import check, ranges

    if not Path(args.path).exists():
        display.error(f"not a file or directory: {args.path}")
        return 1
    with display.working("Reading"):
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
                        f"index left out {ranges(r.left_out) or 'none'}",
                        *r.notes,
                    ]
                )
            )
    return 0


def _cmd_remove(args) -> int:
    registry = _read_registry()
    if args.pack not in registry:
        display.error(f"unknown pack name: {args.pack}", _known(registry))
        return 1
    entry = registry[args.pack]
    pack_path = pack_dir("packs", args.pack) / "pack.db"
    if not pack_path.is_file():
        display.error(f"pack not built: {args.pack}", f"Build it: sagerag build {args.pack}")
        return 1
    found = {d.rel_path for d in documents(pack_path.parent)}
    if args.doc in found and not getattr(args, "yes", False):
        display.say(
            f"This takes {args.doc} out of {args.pack}. The file itself is kept. "
            "To bring it back it has to be read again."
        )
        if not sys.stdin.isatty():
            display.error("not removed: say --yes to remove without being asked")
            return 1
        if input("Take it out? [y/N] ").strip().lower() not in ("y", "yes"):
            display.say("Nothing was changed.")
            return 0
    em = new_emitter()
    code = remove_source(pack_path, args.doc, em.emit)
    if code != 0:
        display.error(f"document not in pack {args.pack}: {args.doc}")
    else:
        # The file is the user's and stays where it is. A build syncs the pack to its
        # folder, so the registry says to pass this one over.
        entry["left_out"] = sorted({*entry.get("left_out", []), args.doc})
        _write_registry(registry)
        display.say(f"Removed {args.doc} from {args.pack}. The file itself is kept.")
    if args.signals_out:
        dump_jsonl(em, args.signals_out)
    return code


def _not_in_folder(pack: Path, folder: Path) -> list[str]:
    """The documents a pack holds whose files are no longer in its folder."""
    if not is_built(pack):
        return []
    return [d.rel_path for d in documents(pack) if not (folder / d.rel_path).is_file()]


def _cmd_build(args) -> int:
    registry = _read_registry()
    if args.name is not None:
        if args.name not in registry:
            display.error(f"unknown pack name: {args.name}", _known(registry))
            return 1
        names = [args.name]
    else:
        names = list(registry)
        if not names:
            display.error(f"no packs registered in {REGISTRY_FILE}", ADD_HINT)
            return 1
    try:
        if args.embed is None:
            with display.starting(DEFAULT_MODEL):
                embedder = resolve_embedder(None)
        else:
            embedder = resolve_embedder(args.embed)
    except (ValueError, ImportError) as exc:
        display.error(f"{exc}")
        return 1

    em = new_emitter()
    codes: list[int] = []
    for name in names:
        entry = registry[name]
        if not Path(entry["dir"]).is_dir():
            display.error(f"source dir missing for {name}: {entry['dir']}")
            codes.append(1)
            continue
        with display.working(name) as status:
            codes.append(
                build_pack(
                    pack_name=name,
                    source_dir=entry["dir"],
                    # Always the new layout: a build never writes over a pack an older version made.
                    pack_path=Path("packs") / name / "pack.db",
                    emit=display.BuildProgress(em.emit, name, status),
                    embedder=embedder,
                    profile=entry.get("profile", DEFAULT_PROFILE),
                    label=entry.get("label"),
                    captions=bool(entry.get("captions")),
                    structure=entry.get("structure", STRUCTURES[0]),
                    leave_out=entry.get("left_out", ()),
                )
            )
        gone = _not_in_folder(Path("packs") / name, Path(entry["dir"]))
        if gone:
            display.say(
                f"{len(gone)} no longer in {entry['dir']}, and kept in {name}: {'; '.join(gone[:5])}"
                + (f"; and {len(gone) - 5} more" if len(gone) > 5 else "")
                + f"\nTo take one out: sagerag remove {name} <document>"
            )
    if args.signals_out:
        dump_jsonl(em, args.signals_out)
    if 1 in codes:
        return 1
    return 2 if 2 in codes else 0


def _cmd_packs(args) -> int:
    """List built packs (read-only): registry.json plus each pack's pack.json."""
    registry = _read_registry()
    built = 0
    rows = []
    if not registry:
        print("no packs", flush=True)
        display.say(ADD_HINT)
    for name, entry in registry.items():
        meta_path = pack_dir("packs", name) / "pack.json"
        if not meta_path.is_file():
            rows.append((name, "", "not built", entry.get("label") or ""))
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        built += 1
        rows.append(
            (
                meta.get("name", name),
                str(meta.get("chunk_count", "?")),
                meta.get("built_at", "?"),
                entry.get("label") or meta.get("label") or "",
            )
        )
    if rows and display.on_screen():
        display.show_packs([(n, c, b[:10], note) for n, c, b, note in rows])
    else:
        for name, chunks, when, note in rows:
            fields = [name, f"{chunks} chunks", f"built {when}"] if chunks else [name, when]
            print("\t".join(fields + ([note] if note else [])))
    em = new_emitter()
    em.emit("PACKS_LISTED", pack_count=built)
    if args.signals_out:
        dump_jsonl(em, args.signals_out)
    return 0


def _cmd_fetch(args) -> int:
    """Restore corpora/ from corpus.json and verify each document's sha256.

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


def _cmd_inspect(args) -> int:
    """Print the last retrieve trace (read-only): last_trace.json, or say none has run."""
    path = Path(args.trace_path)
    found = path.is_file()
    if not found:
        print(f"no retrieve has run yet ({args.trace_path} not found)")
    else:
        trace = json.loads(path.read_text(encoding="utf-8"))
    if found and display.on_screen():
        display.show_trace(trace)
    elif found:
        print(f"query: {trace.get('query', '')}")
        for p in trace.get("packs", []):
            print(f"pack: {p.get('pack_name', '?')}")
            print("  dense:    " + (", ".join(f"{d['id']}(d={d['distance']:.4f})" for d in p.get("dense", [])) or "-"))
            print("  keyword:  " + (", ".join(f"{k['id']}(bm25={k['bm25']:.4f})" for k in p.get("keyword", [])) or "-"))
            print("  fused:    " + (", ".join(f"{f['id']}({f['score']:.4f})" for f in p.get("fused", [])) or "-"))
            print("  returned: " + (", ".join(str(i) for i in p.get("returned", [])) or "-"))
    em = new_emitter()
    em.emit("TRACE_READ", trace_path=str(args.trace_path), found=found)
    if args.signals_out:
        dump_jsonl(em, args.signals_out)
    return 0


def _open(emit, directory, document: str, number: int, args):
    """Show one page; return it, or None with the reason on stderr."""
    try:
        page = open_page(directory, document, number)
    except PageError as exc:
        emit("PAGE_REFUSED", reason=exc.reason, **exc.where)
        display.error(str(exc))
        return None
    emit("PAGE_OPENED", pack_name=page.pack_name, rel_path=page.rel_path, page=page.number)
    if display.on_screen():
        display.show_page(page, pager=not getattr(args, "no_pager", False))
    else:
        print(page.text)
    return page


def _cmd_open(args) -> int:
    """Print one page of a document in a pack, whole."""
    registry = _read_registry()
    if args.pack not in registry:
        display.error(f"unknown pack name: {args.pack}", _known(registry))
        return 1
    directory = pack_dir("packs", args.pack)
    if not (directory / "pack.db").is_file():
        display.error(f"pack not built: {args.pack}", f"Build it: sagerag build {args.pack}")
        return 1
    em = new_emitter()
    page = _open(em.emit, directory, args.document, args.page, args)
    if args.signals_out:
        dump_jsonl(em, args.signals_out)
    return 0 if page else 1


def _cmd_query(args) -> int:
    """Query one built pack and print the cited result. Talks to the pack
    directly: it runs the served path (embed, hybrid search, rerank) and prints
    the block a person reads. The runtime calls no generation model. With no
    question, it opens a read loop over the pack until a blank line or EOF.
    """
    registry = _read_registry()
    if args.pack not in registry:
        display.error(f"unknown pack name: {args.pack}", _known(registry))
        return 1
    built_at = pack_dir("packs", args.pack)
    if not (built_at / "pack.db").is_file():
        display.error(f"pack not built: {args.pack}", f"Build it: sagerag build {args.pack}")
        return 1
    try:
        template = load_template(getattr(args, "template", None))
    except ValueError as exc:
        display.error(f"{exc}")
        return 1
    embedder, reranker = _start_search()
    if embedder is None:
        return 1
    compress = getattr(args, "compress", None)
    sentences = getattr(args, "sentences", None)
    compressor = None
    if compress is not None:
        try:
            compressor = _load_compressor()
        except Exception as exc:  # noqa: BLE001
            display.say(
                f"sagerag: --compress is not installed, so passages are shown whole; install "
                f"'sagerag[compress]' and run 'python -m spacy download xx_sent_ud_sm' ({exc})"
            )
    from sagerag.retrieval.search import retrieve

    em = new_emitter()

    def run(question: str) -> None:
        with display.working("Searching"):
            res = retrieve(
                [built_at],
                question,
                emit=em.emit,
                embedder=embedder,
                reranker=reranker,
                compressor=compressor,
                max_sentences=sentences,
                compress_min_score=compress,
                template=template,
                top_m=getattr(args, "top", None) or DEFAULT_TOP,
                trace_path=Path("last_trace.json"),
            )
        _show(res, args, getattr(args, "template", None) is not None)

    if args.question is not None:
        run(args.question)
    else:
        display.say(f"querying {args.pack}; a blank line or Ctrl-D quits")
        for line in sys.stdin:
            q = line.strip()
            if not q:
                break
            run(q)
    if args.signals_out:
        dump_jsonl(em, args.signals_out)
    return 0


def _cmd_serve(args) -> int:
    import asyncio

    from sagerag.server.app import serve  # lazy: `mcp` is needed only to serve

    # Read the template before --dir moves the process, so a relative path means
    # what it meant where the command was typed.
    try:
        template = load_template(getattr(args, "template", None))
    except ValueError as exc:
        display.error(f"{exc}")
        return 1
    # The server reads registry.json and packs/ from the working directory. A
    # client that launches it (an MCP registration) may start it anywhere, so
    # --dir names the project directory explicitly instead of relying on cwd.
    if getattr(args, "dir", None):
        os.chdir(args.dir)
    asyncio.run(
        serve(
            args.signals_out,
            compress_min_score=getattr(args, "compress", None),
            max_sentences=args.sentences,
            top_m=args.top,
            template=template,
            page_limit=args.pages,
        )
    )
    return 0
