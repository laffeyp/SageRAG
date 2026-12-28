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
from pathlib import Path

from sagerag.blocks import load_template
from sagerag.build import DEFAULT_PROFILE, PROFILES, build_pack, remove_source
from sagerag.corpus import fetch_corpus, load_manifest
from sagerag.embedding import (
    OllamaEmbedder,
    SentenceTransformerEmbedder,
    default_embedder,
)
from sagerag.pack import pack_dir
from sagerag.signals import dump_jsonl, new_emitter

REGISTRY_FILE = "registry.json"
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
        print(f"error: not a file or directory: {args.dir}", file=sys.stderr)
        return 1
    label = (getattr(args, "label", None) or "").strip()
    noted = {"label": label} if label else {}
    registry = _read_registry()
    entry = {"dir": abs_dir, "profile": args.profile, **noted}
    registry[args.name] = entry
    _write_registry(registry)
    em = new_emitter()
    em.emit("SOURCE_REGISTERED", name=args.name, dir_path=abs_dir, **noted)
    if args.signals_out:
        dump_jsonl(em, args.signals_out)
    return 0


def _cmd_remove(args) -> int:
    registry = _read_registry()
    if args.pack not in registry:
        print(f"error: unknown pack name: {args.pack}", file=sys.stderr)
        return 1
    entry = registry[args.pack]
    pack_path = pack_dir("packs", args.pack) / "pack.db"
    if not pack_path.is_file():
        print(f"error: pack not built: {args.pack}", file=sys.stderr)
        return 1
    # Drop the document from the pack's folder too, so a later build does not
    # resurrect it (a build syncs the pack to its folder, sprint 018).
    doc_path = Path(entry["dir"]) / args.doc
    if doc_path.is_file():
        doc_path.unlink()
    em = new_emitter()
    code = remove_source(pack_path, args.doc, em.emit)
    if code != 0:
        print(f"error: document not in pack {args.pack}: {args.doc}", file=sys.stderr)
    if args.signals_out:
        dump_jsonl(em, args.signals_out)
    return code


def _cmd_build(args) -> int:
    registry = _read_registry()
    if args.name is not None:
        if args.name not in registry:
            print(f"error: unknown pack name: {args.name}", file=sys.stderr)
            return 1
        names = [args.name]
    else:
        names = list(registry)
        if not names:
            print(f"error: no packs registered in {REGISTRY_FILE}", file=sys.stderr)
            return 1
    try:
        embedder = resolve_embedder(args.embed)
    except (ValueError, ImportError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    em = new_emitter()
    codes: list[int] = []
    for name in names:
        entry = registry[name]
        if not Path(entry["dir"]).is_dir():
            print(f"error: source dir missing for {name}: {entry['dir']}", file=sys.stderr)
            codes.append(1)
            continue
        codes.append(
            build_pack(
                pack_name=name,
                source_dir=entry["dir"],
                pack_path=pack_dir("packs", name) / "pack.db",
                emit=em.emit,
                embedder=embedder,
                profile=entry.get("profile", DEFAULT_PROFILE),
                label=entry.get("label"),
            )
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
    if not registry:
        print("no packs")
    for name, entry in registry.items():
        meta_path = pack_dir("packs", name) / "pack.json"
        if not meta_path.is_file():
            print(f"{name}\tnot built")
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        built += 1
        label = entry.get("label") or meta.get("label")
        print(
            f"{meta.get('name', name)}\t{meta.get('chunk_count', '?')} chunks\t"
            f"built {meta.get('built_at', '?')}" + (f"\t{label}" if label else "")
        )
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
        print(f"error: manifest not found: {args.manifest}", file=sys.stderr)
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


def _cmd_query(args) -> int:
    """Query one built pack and print the cited result. Talks to the pack
    directly: it runs the served path (embed, hybrid search, rerank) and prints
    the block a person reads. The runtime calls no generation model. With no
    question, it opens a read loop over the pack until a blank line or EOF.
    """
    registry = _read_registry()
    if args.pack not in registry:
        print(f"error: unknown pack name: {args.pack}", file=sys.stderr)
        return 1
    built_at = pack_dir("packs", args.pack)
    if not (built_at / "pack.db").is_file():
        print(f"error: pack not built: {args.pack}", file=sys.stderr)
        return 1
    try:
        template = load_template(getattr(args, "template", None))
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    try:
        embedder = default_embedder()
    except Exception as exc:  # noqa: BLE001 - surface a clean error, not a stack trace
        print(f"error: embedder unavailable: {exc}", file=sys.stderr)
        return 1
    reranker = None
    try:
        from sagerag.reranking import default_reranker
        reranker = default_reranker()
    except Exception as exc:  # noqa: BLE001
        print(f"sagerag: reranker unavailable, returning the un-reranked order ({exc})", file=sys.stderr)
    compress = getattr(args, "compress", None)
    sentences = getattr(args, "sentences", None)
    compressor = None
    if compress is not None:
        try:
            from sagerag.compression import default_compressor
            compressor = default_compressor()
        except Exception as exc:  # noqa: BLE001
            print(f"sagerag: compression unavailable, serving uncompressed; install "
                  f"'sagerag[compress]' and run 'python -m spacy download xx_sent_ud_sm' ({exc})",
                  file=sys.stderr)
    from sagerag.retrieval import retrieve

    em = new_emitter()

    def run(question: str) -> None:
        res = retrieve([built_at], question, emit=em.emit, embedder=embedder,
                       reranker=reranker, compressor=compressor, max_sentences=sentences,
                       compress_min_score=compress, template=template,
                       trace_path=Path("last_trace.json"))
        print("\n\n".join(res.blocks) or "(no relevant passage found in this pack)")

    if args.question is not None:
        run(args.question)
    else:
        print(f"querying {args.pack}; a blank line or Ctrl-D quits", file=sys.stderr)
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
        print("no built packs; run `sagerag add` and `sagerag build` first", file=sys.stderr)
        return 1
    active = args.pack if args.pack in built else built[0]
    if args.pack and args.pack not in built:
        print(f"pack not built: {args.pack}; starting on {active}", file=sys.stderr)
    try:
        template = load_template(getattr(args, "template", None))
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    try:
        embedder = default_embedder()
    except Exception as exc:  # noqa: BLE001
        print(f"error: embedder unavailable: {exc}", file=sys.stderr)
        return 1
    reranker = None
    try:
        from sagerag.reranking import default_reranker
        reranker = default_reranker()
    except Exception as exc:  # noqa: BLE001
        print(f"sagerag: reranker unavailable, returning the un-reranked order ({exc})", file=sys.stderr)
    from sagerag.retrieval import retrieve

    top_m = args.top if getattr(args, "top", None) else 8
    compress = getattr(args, "compress", None)
    max_sentences = args.sentences if getattr(args, "sentences", None) else None
    compressor = None

    def load_compressor():
        from sagerag.compression import default_compressor
        return default_compressor()

    if compress is not None:
        try:
            compressor = load_compressor()
        except Exception as exc:  # noqa: BLE001
            print(f"sagerag: compression unavailable ({exc}); install 'sagerag[compress]'", file=sys.stderr)
            compress = None

    em = new_emitter()
    print("SageRAG REPL: type a line to search the active pack and read the passages it returns.", file=sys.stderr)
    print("No model answers; it is search over your own text. ':help' shows the commands.", file=sys.stderr)
    print(f"packs: {', '.join(built)}", file=sys.stderr)
    print(f"to switch packs, type a colon and the pack's name, e.g. :{built[-1]}", file=sys.stderr)
    print("other commands: :top N  :sentences N  :compress FLOOR|off (0-1, higher keeps fewer)  :packs  :help  :q",
          file=sys.stderr)
    while True:
        try:
            line = input(f"{active}> ")
        except EOFError:
            print()
            break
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
                print("  " + "  ".join(built))
            elif cmd in ("help", "h", "?"):
                print("  SageRAG REPL: search the active pack and read the passages it returns; no model answers.")
                print("  A pack is a searchable database of your documents. Type a line to query it.")
                print(f"  :PACK   switch to another pack by its name, e.g. :{built[-1]}")
                print("  :top N  how many passages come back")
                print("  :sentences N|off   cap each passage to its N most relevant sentences (2 for a couple, ~6 for a paragraph)")
                print("  :compress FLOOR|off   trim passages to the sentences scoring >= FLOOR (0-1, higher keeps fewer)")
                print("  :packs  list the built packs")
                print("  :q      quit (Ctrl-D also quits)")
            elif cmd == "top" and arg1 and arg1.isdigit():
                top_m = int(arg1)
                print(f"  top_m = {top_m}")
            elif cmd == "compress":
                if arg1 is None or arg1 in ("off", "none"):
                    compress = None
                    print("  compression off")
                else:
                    try:
                        floor = float(arg1)
                    except ValueError:
                        print("  usage: :compress FLOOR (0-1) or :compress off")
                        continue
                    try:
                        if compressor is None:
                            compressor = load_compressor()
                        compress = floor
                        print(f"  compression on, floor {floor}")
                    except Exception as exc:  # noqa: BLE001
                        print(f"  compression unavailable ({exc}); install 'sagerag[compress]'")
            elif cmd == "sentences":
                if arg1 is None or arg1 in ("off", "none", "0"):
                    max_sentences = None
                    print("  sentence cap off")
                elif arg1.isdigit():
                    max_sentences = int(arg1)
                    print(f"  each passage capped to {max_sentences} sentence(s)")
                else:
                    print("  usage: :sentences N or :sentences off")
            elif cmd in built:
                active = cmd
            else:
                print(f"  no command or built pack named '{cmd}'")
                print(f"  to switch packs, type one of: {'  '.join(':' + n for n in built)}")
            continue
        res = retrieve([built_dir(active)], q, emit=em.emit, embedder=embedder, reranker=reranker,
                       compressor=(compressor if compress is not None else None),
                       compress_min_score=compress, max_sentences=max_sentences,
                       template=template, trace_path=Path("last_trace.json"), top_m=top_m)
        print("\n\n".join(res.blocks) or "(no relevant passage found)")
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
        print(f"error: {exc}", file=sys.stderr)
        return 1
    # The server reads registry.json and packs/ from the working directory. A
    # client that launches it (an MCP registration) may start it anywhere, so
    # --dir names the project directory explicitly instead of relying on cwd.
    if getattr(args, "dir", None):
        os.chdir(args.dir)
    asyncio.run(serve(args.signals_out, compress_min_score=getattr(args, "compress", None),
                      template=template))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="sagerag")
    sub = parser.add_subparsers(dest="command", required=True)

    p_add = sub.add_parser("add", help="register a source dir (no build)")
    p_add.add_argument("dir")
    p_add.add_argument("--name", required=True)
    p_add.add_argument("--profile", choices=sorted(PROFILES), default=DEFAULT_PROFILE,
                       help="chunking profile for the pack's text kind (default: %(default)s)")
    p_add.add_argument("--for", dest="label", metavar="LABEL",
                       help="a note on what the pack is for, shown by `packs`; it changes nothing else")
    p_add.add_argument("--signals-out", metavar="PATH")
    p_add.set_defaults(func=_cmd_add)

    p_remove = sub.add_parser("remove", help="drop one document from a built pack")
    p_remove.add_argument("pack")
    p_remove.add_argument("doc", help="the document's path relative to the pack's dir")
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
    p_query.add_argument("--compress", type=float, metavar="FLOOR",
                         help="prune passages to sentences scoring >= FLOOR (0-1, try 0.3-0.5); off if unset")
    p_query.add_argument("--sentences", type=int, metavar="N",
                         help="cap each passage to its N most relevant sentences")
    p_query.add_argument("--template", metavar="FILE",
                         help="a text file with {{passages}} where the passages go (and {{pack}} for the pack's name); default: the commentary template")
    p_query.add_argument("--signals-out", metavar="PATH")
    p_query.set_defaults(func=_cmd_query)

    p_repl = sub.add_parser("repl", help="a read loop over the packs; switch packs with a colon and the pack's name, e.g. :books")
    p_repl.add_argument("pack", nargs="?", help="pack to start on (default: the first built pack)")
    p_repl.add_argument("--top", type=int, metavar="N", help="results per query (default 8; change with :top)")
    p_repl.add_argument("--compress", type=float, metavar="FLOOR",
                        help="compress results at this floor, 0-1 (toggle with :compress)")
    p_repl.add_argument("--sentences", type=int, metavar="N",
                        help="cap each passage to its N most relevant sentences (toggle with :sentences)")
    p_repl.add_argument("--template", metavar="FILE",
                        help="a text file with {{passages}} where the passages go (and {{pack}} for the pack's name); default: the commentary template")
    p_repl.add_argument("--signals-out", metavar="PATH")
    p_repl.set_defaults(func=_cmd_repl)

    p_serve = sub.add_parser("serve", help="run the MCP stdio server (stdout is the protocol)")
    p_serve.add_argument("--dir", metavar="PATH",
                         help="run in this directory, where registry.json and packs/ live (default: current directory)")
    p_serve.add_argument("--compress", type=float, metavar="FLOOR",
                         help="prune passages to sentences scoring >= FLOOR (0-1, try 0.3-0.5); off if unset")
    p_serve.add_argument("--template", metavar="FILE",
                         help="a text file with {{passages}} where the passages go (and {{pack}} for the pack's name); default: the commentary template")
    p_serve.add_argument("--signals-out", metavar="PATH")
    p_serve.set_defaults(func=_cmd_serve)

    args = parser.parse_args(argv)
    return args.func(args)
