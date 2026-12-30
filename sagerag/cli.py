"""cli.py -- the build CLI: `sagerag add` and `sagerag build` (spec section 2).

`add` records a source dir in `registry.json` (current directory) and emits
SOURCE_REGISTERED; it builds nothing. `build` reads the registry, resolves an
embedder from `--embed`, and calls `build_pack` per pack under
`packs/<name>/`.

`--embed <adapter:model>` grammar (split on the FIRST colon only, because model
names may contain colons):
    ollama:<model>   OllamaEmbedder(model=<model>)   e.g. ollama:embeddinggemma-2:latest
    st:<model>       SentenceTransformerEmbedder(<model>)
    (omitted)        default_embedder()

Exit codes: 0 clean, 2 some source files skipped, 1 unrecoverable (missing
dir, embed failure, unknown pack name, bad --embed, missing registry).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import threading
from pathlib import Path

from sagerag import display
from sagerag.blocks import load_template
from sagerag.build import DEFAULT_PROFILE, PROFILES, build_pack, remove_source
from sagerag.corpus import fetch_corpus, load_manifest
from sagerag.embedding import (
    DEFAULT_MODEL,
    OllamaEmbedder,
    SentenceTransformerEmbedder,
    default_embedder,
)
from sagerag.extraction import STRUCTURES
from sagerag.pack import pack_dir
from sagerag.reading import PageError, documents, is_built, open_page
from sagerag.reranking import DEFAULT_RERANKER_MODEL
from sagerag.signals import dump_jsonl, new_emitter

REGISTRY_FILE = "registry.json"
DEFAULT_TOP = 8
DEFAULT_PAGES = 5  # server.PAGE_LIMIT, not imported here: `mcp` is needed only to serve
ADD_HINT = "Add one: sagerag add ~/docs --name mydocs"
EMBED_HELP = (
    "embedding backend as <adapter:model>, split on the first colon: "
    "'ollama:<model>' (e.g. ollama:embeddinggemma-2:latest) or "
    "'st:<hf-model-id>' (sentence-transformers); omitted = in-process default"
)


def _read_registry() -> dict:
    path = Path(REGISTRY_FILE)
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _write_registry(registry: dict) -> None:
    Path(REGISTRY_FILE).write_text(json.dumps(registry, indent=2) + "\n", encoding="utf-8")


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
        from sagerag.reranking import default_reranker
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


class _SearchInBackground:
    """Search starting while the person reads the hints and types. A download is not hidden
    this way: it takes minutes and is announced."""

    def __init__(self):
        self._loaded = None
        self._thread = None
        if display.missing_parts(*SEARCH_PARTS):
            self._loaded = _start_search()
        else:
            display.quiet_libraries()
            self._thread = threading.Thread(target=self._load, daemon=True)
            self._thread.start()

    def _load(self):
        self._found = _load_search()

    def get(self):
        if self._loaded is None:
            with display.working("Loading embedding model and reranker"):
                self._thread.join()
            self._loaded = _report(*self._found)
        return self._loaded


def _load_compressor():
    from sagerag.compression import DEFAULT_COMPRESSOR_MODEL, default_compressor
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


def resolve_embedder(spec: str | None):
    """Map an `--embed` spec to an Embedder. Raises ValueError on a malformed spec."""
    if spec is None:
        return default_embedder()
    adapter, sep, model = spec.partition(":")
    if not sep or not model:
        raise ValueError(f"--embed must be <adapter:model>, got {spec!r}")
    if adapter == "ollama":
        return OllamaEmbedder(model=model)
    if adapter == "st":
        return SentenceTransformerEmbedder(model)
    raise ValueError(f"unknown embed adapter {adapter!r}; expected 'ollama' or 'st'")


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
    from sagerag.checking import check, ranges

    if not Path(args.path).exists():
        display.error(f"not a file or directory: {args.path}")
        return 1
    with display.working("Reading"):
        reports = check(args.path)
    if display.on_screen():
        display.show_check(reports)
    else:
        for r in reports:
            print("\t".join([r.name, f"{r.pages} pages", f"{r.bookmarks} bookmarks", f"{r.depth} levels",
                             f"index left out {ranges(r.left_out) or 'none'}", *r.notes]))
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
        display.say(f"This takes {args.doc} out of {args.pack}. The file itself is kept. "
                    "To bring it back it has to be read again.")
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
            display.say(f"{len(gone)} no longer in {entry['dir']}, and kept in {name}: {'; '.join(gone[:5])}"
                        + (f"; and {len(gone) - 5} more" if len(gone) > 5 else "")
                        + f"\nTo take one out: sagerag remove {name} <document>")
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
        rows.append((meta.get("name", name), str(meta.get("chunk_count", "?")),
                     meta.get("built_at", "?"), entry.get("label") or meta.get("label") or ""))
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
    res = fetch_corpus(
        manifest, Path(args.corpora_dir), report=lambda s: print(s, file=sys.stderr)
    )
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
            print("  dense:    " + (", ".join(
                f"{d['id']}(d={d['distance']:.4f})" for d in p.get("dense", [])) or "-"))
            print("  keyword:  " + (", ".join(
                f"{k['id']}(bm25={k['bm25']:.4f})" for k in p.get("keyword", [])) or "-"))
            print("  fused:    " + (", ".join(
                f"{f['id']}({f['score']:.4f})" for f in p.get("fused", [])) or "-"))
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
            display.say(f"sagerag: --compress is not installed, so passages are shown whole; install "
                  f"'sagerag[compress]' and run 'python -m spacy download xx_sent_ud_sm' ({exc})")
    from sagerag.retrieval import retrieve

    em = new_emitter()

    def run(question: str) -> None:
        with display.working("Searching"):
            res = retrieve([built_at], question, emit=em.emit, embedder=embedder,
                           reranker=reranker, compressor=compressor, max_sentences=sentences,
                           compress_min_score=compress, template=template,
                           top_m=getattr(args, "top", None) or DEFAULT_TOP,
                           trace_path=Path("last_trace.json"))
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


def _cmd_repl(args) -> int:
    """A read loop over the built packs. Type a line to retrieve against the
    active pack. Commands: `:PACK` switch pack (`:books`), `:packs` list, `:top N` set how
    many results come back, `:compress FLOOR` / `:compress off` toggle
    compression, `:q` or Ctrl-D quit. The embedder and reranker load once and are
    reused. No model generates; the loop prints the cited passages.
    """
    try:
        import readline  # noqa: F401 -- binds arrow-key history and line editing to input()
    except ImportError:
        pass
    registry = _read_registry()

    def built_dir(name):
        if name not in registry:
            return None
        d = pack_dir("packs", name)
        return d if (d / "pack.db").is_file() else None

    built = [n for n in registry if built_dir(n)]
    if not built:
        display.error("no built packs", "Build one: sagerag build" if registry else ADD_HINT)
        return 1
    active = args.pack if args.pack in built else built[0]
    if args.pack and args.pack not in built:
        display.say(f"pack not built: {args.pack}; starting on {active}")
    try:
        template = load_template(getattr(args, "template", None))
    except ValueError as exc:
        display.error(f"{exc}")
        return 1
    search = _SearchInBackground()
    from sagerag.retrieval import retrieve

    top_m = getattr(args, "top", None) or DEFAULT_TOP
    compress = getattr(args, "compress", None)
    max_sentences = args.sentences if getattr(args, "sentences", None) else None
    compressor = None

    if compress is not None:
        try:
            compressor = _load_compressor()
        except Exception as exc:  # noqa: BLE001
            display.say(f"sagerag: --compress is not installed ({exc}); install 'sagerag[compress]'")
            compress = None

    em = new_emitter()
    rows: list[dict] = []  # the passages last shown
    page = None  # the page last opened, and the pack it is in

    def hints(console=None):
        # One list for the opening screen and `:help`, so neither says less.
        # <angle brackets> mark what the person supplies, as in git's help.
        console = console or display.out()
        display.say("Type a question to get the passages that match it. They are the documents' own\n"
                    "words; no LLM writes an answer.\n\n"
                    f"Packs:         {', '.join(built)}\n"
                    f"Current pack:  {active}\n\n"
                    "Commands:", console)
        display.show_commands([
            (":<pack>", "switch to another pack"),
            (":open <n>", "read the whole page passage n came from"),
            (":next, :back", "turn the page"),
            (":packs", "list the packs"),
            (":top <k>", f"return k passages per question (now {top_m})"),
            (":sentences <n>|off", "keep the n most relevant sentences of each passage "
                                   f"(now {max_sentences or 'off'})"),
            (":compress <score>|off", "drop sentences scoring below this, 0 to 1; try 0.3 to 0.5 "
                                      f"(now {'off' if compress is None else compress})"),
            (":help", "show this list"),
            (":q", "quit"),
        ], console=console)
        if display.on_screen() and not getattr(args, "no_pager", False):
            display.say("\nLong results open in a pager: space for the next page, q to come back.", console)

    display.say("SageRAG: search your own documents.\n")
    hints(display.err())
    display.say("")
    while True:
        try:
            line = input(f"{active}> ")
        except EOFError:
            print()
            break
        except KeyboardInterrupt:  # as in any shell: drop the line, keep the loop
            print()
            continue
        q = line.strip()
        if not q:
            continue
        if q.startswith(":"):
            parts = q[1:].split()
            cmd = parts[0] if parts else ""
            arg1 = parts[1] if len(parts) > 1 else None
            if cmd in ("q", "quit", "exit"):
                break
            if cmd in ("packs", "p", ""):
                print("  " + "  ".join(f"*{n}" if n == active else n for n in built))
            elif cmd in ("help", "h", "?"):
                hints()
            elif cmd == "open":
                if arg1 and arg1.isdigit() and 1 <= int(arg1) <= len(rows):
                    row = rows[int(arg1) - 1]
                    opened = _open(em.emit, found_in, row["rel_path"], row["page"] or row["part"] or 1, args)
                    page = (found_in, opened) if opened else page
                else:
                    print(f"  usage: :open <n>, 1 to {len(rows)}" if rows else "  ask a question first, then :open <n>")
            elif cmd in ("next", "back"):
                if page is None:
                    print("  open a page first: :open <n>")
                else:
                    where, at = page
                    number = at.number + (1 if cmd == "next" else -1)
                    if 1 <= number <= at.last:
                        page = (where, _open(em.emit, where, at.rel_path, number, args) or at)
                    else:
                        print(f"  that is the {'last' if cmd == 'next' else 'first'} {at.unit}")
            elif cmd == "top":
                if arg1 and arg1.isdigit() and int(arg1) > 0:
                    top_m = int(arg1)
                    print(f"  {top_m} passages per question")
                else:
                    print("  usage: :top <k>")
            elif cmd == "compress":
                if arg1 is None or arg1 in ("off", "none"):
                    compress = None
                    print("  passages are shown whole")
                else:
                    try:
                        floor = float(arg1)
                    except ValueError:
                        print("  usage: :compress <score>|off, score from 0 to 1")
                        continue
                    try:
                        if compressor is None:
                            compressor = _load_compressor()
                        compress = floor
                        print(f"  sentences scoring below {floor} are dropped")
                    except Exception as exc:  # noqa: BLE001
                        print(f"  :compress is not installed ({exc}); install 'sagerag[compress]'")
            elif cmd == "sentences":
                if arg1 is None or arg1 in ("off", "none", "0"):
                    max_sentences = None
                    print("  sentence cap off")
                elif arg1.isdigit():
                    max_sentences = int(arg1)
                    print(f"  each passage capped to {max_sentences} sentence(s)")
                else:
                    print("  usage: :sentences <n>|off")
            elif cmd in built:
                active = cmd
            else:
                print(f"  no command or built pack named '{cmd}'")
                print(f"  to switch packs, type one of: {'  '.join(':' + n for n in built)}")
            continue
        try:
            embedder, reranker = search.get()
            if embedder is None:
                return 1
            with display.working("Searching"):
                res = retrieve([built_dir(active)], q, emit=em.emit, embedder=embedder, reranker=reranker,
                               compressor=(compressor if compress is not None else None),
                               compress_min_score=compress, max_sentences=max_sentences,
                               template=template, trace_path=Path("last_trace.json"), top_m=top_m)
            rows, found_in = (res.packs[0].rows if res.packs else []), built_dir(active)
            _show(res, args, getattr(args, "template", None) is not None)
        except KeyboardInterrupt:
            print()
    if args.signals_out:
        dump_jsonl(em, args.signals_out)
    return 0


def _cmd_serve(args) -> int:
    import asyncio

    from sagerag.server import serve  # lazy: `mcp` is needed only to serve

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
    asyncio.run(serve(args.signals_out, compress_min_score=getattr(args, "compress", None),
                      max_sentences=args.sentences, top_m=args.top, template=template,
                      page_limit=args.pages))
    return 0


HELP = f"""\
usage: sagerag <command> [options]

Search your own documents and read the passages that match.

Commands:
  check <folder|file>        say what to look at in each book before building it
  add <folder|file>          name a folder of documents, or add a file to a pack
      --name <pack>          the pack's name (required)
      --profile <kind>       prose, technical, or code; sets the chunk size
                             (default {DEFAULT_PROFILE})
      --for <note>           what the pack is for; shown by packs and over MCP
      --captions             have a vision model describe the figures (slow)
      --structure <kind>     docling, or own: what divides and titles a PDF
                             (default docling)
  build [<pack>]             read, chunk, and embed one pack, or all of them
      --embed <model>        another embedding model: ollama:<name> or st:<name>
  packs                      list your packs
  remove <pack> <document>   take one document out; the file itself is kept
      --yes                  do not ask first

  query <pack> [<question>]  print the passages that match your question
      --top <k>              return k passages (default {DEFAULT_TOP})
      --sentences <n>        keep the n most relevant sentences of each passage
      --compress <score>     drop sentences scoring below this, from 0 to 1;
                             try 0.3 to 0.5
      --template <file>      set the passages into your text, at {{{{passages}}}}
      --no-pager             print long results straight to the terminal
  open <pack> <document> <page>
                             read one page whole
  repl [<pack>]              keep asking; switch packs and settings as you go
      (same options as query)
  serve                      let an AI assistant search your packs, over MCP
      --dir <folder>         where registry.json and packs/ are (default: here)
      --pages <n>            let it open n pages per question; 0 for none
                             (default {DEFAULT_PAGES})
      (same options as query, except --no-pager)

  inspect last               show how the last search ranked its passages
  fetch                      restore the documents listed in corpus.json

Examples:
  sagerag add ~/docs --name mydocs
  sagerag build mydocs
  sagerag query mydocs "your question" --top 3

'sagerag <command> --help' has the full detail on one command.
"""


class _MainParser(argparse.ArgumentParser):
    """The top-level help is written out: argparse would list the commands and
    hide every option one level down."""

    def format_help(self) -> str:
        return HELP


def _positive(text: str) -> int:
    if not text.isdigit() or int(text) == 0:
        raise argparse.ArgumentTypeError(f"must be a whole number above 0, got {text!r}")
    return int(text)


def _add_search_options(parser, *, pager: bool) -> None:
    """The settings of a search, the same for `query`, `repl`, and `serve`."""
    parser.add_argument("--top", type=_positive, default=DEFAULT_TOP, metavar="<k>",
                        help="return k passages per question (default %(default)s)")
    parser.add_argument("--sentences", type=_positive, metavar="<n>",
                        help="keep the n most relevant sentences of each passage")
    parser.add_argument("--compress", type=float, metavar="<score>",
                        help="drop sentences scoring below this, 0 to 1; try 0.3 to 0.5")
    parser.add_argument("--template", metavar="<file>",
                        help="a text file with {{passages}} where the passages go, and {{pack}} for the "
                             "pack's name; default: the commentary template")
    if pager:
        parser.add_argument("--no-pager", action="store_true",
                            help="print long results straight to the terminal, not through the pager")


def main(argv=None) -> int:
    parser = _MainParser(prog="sagerag")
    sub = parser.add_subparsers(dest="command", required=True, metavar="<command>",
                                parser_class=argparse.ArgumentParser)

    p_add = sub.add_parser("add", help="register a source dir (no build)")
    p_add.add_argument("dir", help="a folder of documents, or one file")
    p_add.add_argument("--name", required=True, help="the pack's name")
    p_add.add_argument("--profile", choices=sorted(PROFILES), default=DEFAULT_PROFILE,
                       help="chunking profile for the pack's text kind (default: %(default)s)")
    p_add.add_argument("--for", dest="label", metavar="LABEL",
                       help="a note on what the pack is for, shown by `packs`; it changes nothing else")
    p_add.add_argument("--captions", action="store_true",
                       help="have a vision model describe each figure and make the description "
                            "searchable; it is the vision model's text, not the book's, and it is slow")
    p_add.add_argument("--structure", choices=STRUCTURES, default=STRUCTURES[0],
                       help="how a PDF is divided and titled: by Docling's own structure, or by "
                            "SageRAG's earlier rules (default: %(default)s)")
    p_add.add_argument("--signals-out", metavar="PATH")
    p_add.set_defaults(func=_cmd_add)

    p_check = sub.add_parser("check", help="say what to look at in each book before building it")
    p_check.add_argument("path", help="a folder of documents, or one file")
    p_check.set_defaults(func=_cmd_check)

    p_remove = sub.add_parser("remove", help="take one document out of a pack; the file itself is kept")
    p_remove.add_argument("pack")
    p_remove.add_argument("doc", help="the document's path relative to the pack's dir")
    p_remove.add_argument("--yes", action="store_true", help="do not ask first")
    p_remove.add_argument("--signals-out", metavar="PATH")
    p_remove.set_defaults(func=_cmd_remove)

    p_build = sub.add_parser("build", help="build one or all registered packs")
    p_build.add_argument("name", nargs="?")
    p_build.add_argument("--embed", metavar="ADAPTER:MODEL", help=EMBED_HELP)
    p_build.add_argument("--signals-out", metavar="PATH")
    p_build.set_defaults(func=_cmd_build)

    p_packs = sub.add_parser("packs", help="list built packs (read-only)")
    p_packs.add_argument("--signals-out", metavar="PATH")
    p_packs.set_defaults(func=_cmd_packs)

    p_fetch = sub.add_parser("fetch", help="restore corpora/ from corpus.json (verify sha256)")
    p_fetch.add_argument("--manifest", default="corpus.json", metavar="PATH")
    p_fetch.add_argument("--corpora-dir", default="corpora", metavar="DIR")
    p_fetch.set_defaults(func=_cmd_fetch)

    p_inspect = sub.add_parser("inspect", help="print the last retrieve trace (read-only)")
    p_inspect.add_argument("what", choices=["last"])
    p_inspect.add_argument("--trace-path", default="last_trace.json", metavar="PATH")
    p_inspect.add_argument("--signals-out", metavar="PATH")
    p_inspect.set_defaults(func=_cmd_inspect)

    p_query = sub.add_parser("query", help="query a built pack and print the cited result")
    p_query.add_argument("pack")
    p_query.add_argument("question", nargs="?", help="omit to open a read loop over the pack")
    _add_search_options(p_query, pager=True)
    p_query.add_argument("--signals-out", metavar="PATH")
    p_query.set_defaults(func=_cmd_query)

    p_open = sub.add_parser("open", help="read one page of a document whole")
    p_open.add_argument("pack")
    p_open.add_argument("document", help="its file name as cited, or enough of it to tell it from the others")
    p_open.add_argument("page", type=_positive, help="the page number as cited (p.42), or the part number")
    p_open.add_argument("--no-pager", action="store_true",
                        help="print a long page straight to the terminal, not through the pager")
    p_open.add_argument("--signals-out", metavar="PATH")
    p_open.set_defaults(func=_cmd_open)

    p_repl = sub.add_parser("repl", help="a read loop over the packs; switch packs with :<pack>")
    p_repl.add_argument("pack", nargs="?", help="pack to start on (default: the first built pack)")
    _add_search_options(p_repl, pager=True)
    p_repl.add_argument("--signals-out", metavar="PATH")
    p_repl.set_defaults(func=_cmd_repl)

    p_serve = sub.add_parser("serve", help="run the MCP stdio server (stdout is the protocol)")
    p_serve.add_argument("--dir", metavar="PATH",
                         help="run in this directory, where registry.json and packs/ live (default: current directory)")
    p_serve.add_argument("--pages", type=int, default=DEFAULT_PAGES, metavar="<n>",
                         help="let the assistant open up to n pages for each question; 0 turns opening off "
                              "(default %(default)s)")
    _add_search_options(p_serve, pager=False)
    p_serve.add_argument("--signals-out", metavar="PATH")
    p_serve.set_defaults(func=_cmd_serve)

    if not (sys.argv[1:] if argv is None else argv):
        parser.print_help()
        return 0
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        return 130  # the shell's code for a run stopped by Ctrl-C
