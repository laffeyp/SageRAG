"""The read loop: ask, open pages, switch packs and settings."""

from __future__ import annotations

import threading
from pathlib import Path

from sagerag.cli import display
from sagerag.cli.commands import (
    ADD_HINT,
    SEARCH_PARTS,
    TOP,
    _load_compressor,
    _load_search,
    _open,
    _report,
    _show,
    _start_search,
)
from sagerag.packs.registry import PACK_DB, PACKS_FOLDER, pack_dir, read_registry
from sagerag.packs.store import FoundPassage
from sagerag.retrieval.presentation import load_template
from sagerag.retrieval.search import LAST_TRACE
from sagerag.signals import dump_jsonl, new_emitter

PACK_HINT = ":<pack>"
PACKS_HINT = ":packs"
HELP_HINT = ":help"
QUIT_HINT = ":q"
QUIT = "quit"
Q = "q"
EXIT = "exit"
PACKS = "packs"
PACKS_SHORT = "p"
SEARCHING = "Searching"
HELP = "help"
HELP_SHORT = "h"
OPEN = "open"
OFF = "off"
NEXT = "next"
BACK = "back"
TOP_COMMAND = "top"
COMPRESS = "compress"
SENTENCES = "sentences"
NONE = "none"
LAST = "last"
FIRST = "first"
ZERO = "0"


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
    registry = read_registry()

    def built_dir(name):
        if name not in registry:
            return None
        d = pack_dir(PACKS_FOLDER, name)
        return d if (d / PACK_DB).is_file() else None

    built = [n for n in registry if built_dir(n)]
    if not built:
        display.error("no built packs", "Build one: sagerag build" if registry else ADD_HINT)
        return 1
    active = args.pack if args.pack in built else built[0]
    if args.pack and args.pack not in built:
        display.say(f"pack not built: {args.pack}; starting on {active}")
    try:
        template = load_template(args.template)
    except ValueError as exc:
        display.error(f"{exc}")
        return 1
    search = _SearchInBackground()
    from sagerag.retrieval.search import retrieve

    top_m = args.top or TOP
    compress = args.compress
    max_sentences = args.sentences if args.sentences else None
    compressor = None

    if compress is not None:
        try:
            compressor = _load_compressor()
        except Exception as exc:  # noqa: BLE001
            display.say(f"sagerag: --compress is not installed ({exc}); install 'sagerag[compress]'")
            compress = None

    em = new_emitter()
    rows: list[FoundPassage] = []  # the passages last shown
    found_in = None  # and the pack they are from
    page = None  # the page last opened, and the pack it is in

    def hints(console=None):
        # One list for the opening screen and `:help`, so neither says less.
        # <angle brackets> mark what the person supplies, as in git's help.
        console = console or display.out()
        display.say(
            "Type a question to get the passages that match it. They are the documents' own\n"
            "words; no LLM writes an answer.\n\n"
            f"Packs:         {', '.join(built)}\n"
            f"Current pack:  {active}\n\n"
            "Commands:",
            console,
        )
        display.show_commands(
            [
                (PACK_HINT, "switch to another pack"),
                (":open <n>", "read the whole page passage n came from"),
                (":next, :back", "turn the page"),
                (PACKS_HINT, "list the packs"),
                (":top <k>", f"return k passages per question (now {top_m})"),
                (
                    ":sentences <n>|off",
                    f"keep the n most relevant sentences of each passage (now {max_sentences or OFF})",
                ),
                (
                    ":compress <score>|off",
                    "drop sentences scoring below this, 0 to 1; try 0.3 to 0.5 "
                    f"(now {OFF if compress is None else compress})",
                ),
                (HELP_HINT, "show this list"),
                (QUIT_HINT, QUIT),
            ],
            console=console,
        )
        if display.on_screen() and not args.no_pager:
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
            if cmd in (Q, QUIT, EXIT):
                break
            if cmd in (PACKS, PACKS_SHORT, ""):
                print("  " + "  ".join(f"*{n}" if n == active else n for n in built))
            elif cmd in (HELP, HELP_SHORT, "?"):
                hints()
            elif cmd == OPEN:
                if arg1 and arg1.isdigit() and 1 <= int(arg1) <= len(rows):
                    row = rows[int(arg1) - 1]
                    opened = _open(em.emit, found_in, row.rel_path, row.page or row.part or 1, args)
                    page = (found_in, opened) if opened else page
                else:
                    print(f"  usage: :open <n>, 1 to {len(rows)}" if rows else "  ask a question first, then :open <n>")
            elif cmd in (NEXT, BACK):
                if page is None:
                    print("  open a page first: :open <n>")
                else:
                    where, at = page
                    number = at.number + (1 if cmd == NEXT else -1)
                    if 1 <= number <= at.last:
                        page = (where, _open(em.emit, where, at.rel_path, number, args) or at)
                    else:
                        print(f"  that is the {LAST if cmd == NEXT else FIRST} {at.unit}")
            elif cmd == TOP_COMMAND:
                if arg1 and arg1.isdigit() and int(arg1) > 0:
                    top_m = int(arg1)
                    print(f"  {top_m} passages per question")
                else:
                    print("  usage: :top <k>")
            elif cmd == COMPRESS:
                if arg1 is None or arg1 in (OFF, NONE):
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
            elif cmd == SENTENCES:
                if arg1 is None or arg1 in (OFF, NONE, ZERO):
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
            with display.working(SEARCHING):
                res = retrieve(
                    [built_dir(active)],
                    q,
                    emit=em.emit,
                    embedder=embedder,
                    reranker=reranker,
                    compressor=(compressor if compress is not None else None),
                    compress_min_score=compress,
                    max_sentences=max_sentences,
                    template=template,
                    trace_path=Path(LAST_TRACE),
                    top_m=top_m,
                )
            rows, found_in = (res.packs[0].rows if res.packs else []), built_dir(active)
            _show(res, args, args.template is not None)
        except KeyboardInterrupt:
            print()
    if args.signals_out:
        dump_jsonl(em, args.signals_out)
    return 0
