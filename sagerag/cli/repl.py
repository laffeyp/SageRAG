"""The read loop: ask, open pages, switch packs and settings.

A line is a question for the active pack, and the passages that match it are printed with their
citations; no model writes an answer. A line that starts with a colon is a command, or the name
of a pack to switch to. The embedder and the reranker load once and serve every question.
"""

from __future__ import annotations

import argparse
import threading
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from rich.console import Console

from sagerag.cli import display
from sagerag.cli.commands import (
    ADD_HINT,
    SEARCH_PARTS,
    load_compressor,
    load_search,
    report,
    show,
    start_search,
    view_page,
)
from sagerag.inference.embedding import Embedder
from sagerag.inference.pruning import Compressor
from sagerag.inference.reranking import Reranker
from sagerag.packs.registry import PACK_DB, PACKS_FOLDER, TOP, pack_dir, read_registry
from sagerag.packs.store import FoundPassage, Page
from sagerag.retrieval.presentation import load_template
from sagerag.retrieval.search import SearchModels, SearchSettings, retrieve
from sagerag.signals import dump_jsonl, new_emitter

PACK_HINT = ":<pack>"
PACKS_HINT = ":packs"
HELP_HINT = ":help"
QUIT_HINT = ":q"
COMMAND_MARK = ":"
NO_WORD = ""  # a colon alone
QUIT = "quit"
Q = "q"
EXIT = "exit"
PACKS = "packs"
PACKS_SHORT = "p"
SEARCHING = "Searching"
HELP = "help"
HELP_SHORT = "h"
HELP_MARK = "?"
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

    def __init__(self) -> None:
        self._loaded: tuple[Embedder | None, Reranker | None] | None = None
        self._found: tuple[Embedder | None, Reranker | None, Exception | None] = (None, None, None)
        self._thread = threading.Thread(target=self._load, daemon=True)
        if display.missing_parts(*SEARCH_PARTS):
            self._loaded = start_search()
        else:
            display.quiet_libraries()
            self._thread.start()

    def _load(self) -> None:
        self._found = load_search()

    def get(self) -> tuple[Embedder | None, Reranker | None]:
        """The embedder and the reranker, after waiting for what is still loading."""
        if self._loaded is None:
            with display.working("Loading embedding model and reranker"):
                self._thread.join()
            self._loaded = report(*self._found)
        return self._loaded


class Repl:
    """The read loop's state: the packs, the settings, the passages last shown, the page last opened."""

    def __init__(self, built: list[str], active: str, settings: SearchSettings, args: argparse.Namespace) -> None:
        self._built = built
        self._active = active
        self._settings = settings
        self._args = args
        self._search = _SearchInBackground()
        self._pruner: Compressor | None = None
        if settings.compress is not None:
            self._load_pruner_at_start()
        self._signals = new_emitter()
        self._shown: tuple[Path, list[FoundPassage]] = (Path(), [])  # the passages last shown, and their pack
        self._opened: tuple[Path, Page] | None = None  # the page last opened, and its pack
        self._code: int | None = None  # the exit code, once the loop is to end
        self._commands = self._command_table()

    def run(self) -> int:
        """Read lines until a quit word or Ctrl-D (0), or until search cannot start (1)."""
        display.say("SageRAG: search your own documents.\n")
        self._print_hints(display.err())
        display.say("")
        while self._code is None:
            self._read_line()
        if self._code == 0 and self._args.signals_out:
            dump_jsonl(self._signals, self._args.signals_out)
        return self._code

    def _load_pruner_at_start(self) -> None:
        """Load the pruner `--compress` asks for; when it cannot be had, passages stay whole."""
        try:
            self._pruner = load_compressor()
        except Exception as exc:  # noqa: BLE001 - an optional extra: its import or model load may fail in any way
            display.say(f"sagerag: --compress is not installed ({exc}); install 'sagerag[compress]'")
            self._settings = replace(self._settings, compress=None)

    def _command_table(self) -> dict[str, Callable[[str | None], None]]:
        """What is typed after the colon, and the method it calls."""
        return {
            Q: self._quit,
            QUIT: self._quit,
            EXIT: self._quit,
            PACKS: self._list_packs,
            PACKS_SHORT: self._list_packs,
            NO_WORD: self._list_packs,
            HELP: self._help,
            HELP_SHORT: self._help,
            HELP_MARK: self._help,
            OPEN: self._open,
            NEXT: self._next,
            BACK: self._back,
            TOP_COMMAND: self._top,
            SENTENCES: self._sentences,
            COMPRESS: self._compress,
        }

    def _read_line(self) -> None:
        try:
            line = input(f"{self._active}> ")
        except EOFError:
            print()
            self._code = 0
        except KeyboardInterrupt:  # as in any shell: drop the line, keep the loop
            print()
        else:
            self._handle(line.strip())

    def _handle(self, line: str) -> None:
        """Run a command, switch to a pack, or ask a question."""
        if not line:
            return
        if not line.startswith(COMMAND_MARK):
            self._ask(line)
            return
        words = line.removeprefix(COMMAND_MARK).split()
        word = words[0] if words else NO_WORD
        argument = words[1] if len(words) > 1 else None
        if word in self._commands:
            self._commands[word](argument)
        elif word in self._built:
            self._active = word
        else:
            print(f"  no command or built pack named '{word}'")
            print(f"  to switch packs, type one of: {'  '.join(':' + name for name in self._built)}")

    def _ask(self, question: str) -> None:
        """Print the active pack's passages for the question. Ctrl-C drops the question."""
        try:
            embedder, reranker = self._search.get()
            if embedder is None:
                self._code = 1
                return
            where = pack_dir(PACKS_FOLDER, self._active)
            models = SearchModels(embedder, reranker, self._pruner)
            with display.working(SEARCHING):
                result = retrieve([where], question, self._settings, models, emit=self._signals.emit)
            self._shown = (where, result.packs[0].rows if result.packs else [])
            show(result, self._args, template_given=self._args.template is not None)
        except KeyboardInterrupt:
            print()

    def _print_hints(self, console: Console) -> None:
        """What to type: one list for the opening screen and `:help`, so neither says less."""
        display.say(
            "Type a question to get the passages that match it. They are the documents' own\n"
            "words; no LLM writes an answer.\n\n"
            f"Packs:         {', '.join(self._built)}\n"
            f"Current pack:  {self._active}\n\n"
            "Commands:",
            console,
        )
        display.show_commands(self._command_rows(), console=console)
        if display.on_screen() and not self._args.no_pager:
            display.say("\nLong results open in a pager: space for the next page, q to come back.", console)

    def _command_rows(self) -> list[tuple[str, str]]:
        """Each command and what it does, with the settings as they are."""
        now = self._settings
        # <angle brackets> mark what the person supplies, as in git's help.
        return [
            (PACK_HINT, "switch to another pack"),
            (":open <n>", "read the whole page passage n came from"),
            (":next, :back", "turn the page"),
            (PACKS_HINT, "list the packs"),
            (":top <k>", f"return k passages per question (now {now.top})"),
            (":sentences <n>|off", f"keep the n most relevant sentences of each passage (now {now.sentences or OFF})"),
            (
                ":compress <score>|off",
                "drop sentences scoring below this, 0 to 1; try 0.3 to 0.5 "
                f"(now {OFF if now.compress is None else now.compress})",
            ),
            (HELP_HINT, "show this list"),
            (QUIT_HINT, QUIT),
        ]

    def _quit(self, argument: str | None) -> None:
        self._code = 0

    def _list_packs(self, argument: str | None) -> None:
        print("  " + "  ".join(f"*{name}" if name == self._active else name for name in self._built))

    def _help(self, argument: str | None) -> None:
        self._print_hints(display.out())

    def _open(self, argument: str | None) -> None:
        """Show the page that passage `argument` of those last shown came from."""
        where, rows = self._shown
        if argument and argument.isdecimal() and 1 <= int(argument) <= len(rows):
            row = rows[int(argument) - 1]
            self._show_page(where, row.rel_path, row.page or row.part or 1)
        elif rows:
            print(f"  usage: :open <n>, 1 to {len(rows)}")
        else:
            print("  ask a question first, then :open <n>")

    def _next(self, argument: str | None) -> None:
        self._turn_page(1, LAST)

    def _back(self, argument: str | None) -> None:
        self._turn_page(-1, FIRST)

    def _turn_page(self, step: int, end: str) -> None:
        """Show the page `step` from the one last opened; `end` names the page there is none beyond."""
        if self._opened is None:
            print("  open a page first: :open <n>")
            return
        where, page = self._opened
        number = page.number + step
        if 1 <= number <= page.last:
            self._show_page(where, page.rel_path, number)
        else:
            print(f"  that is the {end} {page.unit}")

    def _show_page(self, where: Path, rel_path: str, number: int) -> None:
        """Show a page and keep it as the one last opened; a refused page changes nothing."""
        page = view_page(self._signals.emit, where, rel_path, number, self._args)
        if page is not None:
            self._opened = (where, page)

    def _top(self, argument: str | None) -> None:
        if argument and argument.isdecimal() and int(argument) > 0:
            self._settings = replace(self._settings, top=int(argument))
            print(f"  {self._settings.top} passages per question")
        else:
            print("  usage: :top <k>")

    def _sentences(self, argument: str | None) -> None:
        if argument is None or argument in (OFF, NONE, ZERO):
            self._settings = replace(self._settings, sentences=None)
            print("  sentence cap off")
        elif argument.isdecimal():
            self._settings = replace(self._settings, sentences=int(argument))
            print(f"  each passage capped to {self._settings.sentences} sentence(s)")
        else:
            print("  usage: :sentences <n>|off")

    def _compress(self, argument: str | None) -> None:
        """Set or lift the score below which sentences are dropped; the pruner loads on first use."""
        if argument is None or argument in (OFF, NONE):
            self._settings = replace(self._settings, compress=None)
            print("  passages are shown whole")
            return
        try:
            floor = float(argument)
        except ValueError:
            print("  usage: :compress <score>|off, score from 0 to 1")
            return
        try:
            if self._pruner is None:
                self._pruner = load_compressor()
        except Exception as exc:  # noqa: BLE001 - an optional extra: its import or model load may fail in any way
            print(f"  :compress is not installed ({exc}); install 'sagerag[compress]'")
            return
        self._settings = replace(self._settings, compress=floor)
        print(f"  sentences scoring below {floor} are dropped")


def _bind_line_editing() -> None:
    """Give `input` history and arrow keys, where the system has readline."""
    try:
        # Not on every system, and at the top of the file it would change every command's prompts.
        import readline  # noqa: F401, PLC0415
    except ImportError:
        pass


def _cmd_repl(args: argparse.Namespace) -> int:
    """Start the read loop on the built packs; 1 when none is built or the template cannot be used."""
    _bind_line_editing()
    registry = read_registry()
    built = [name for name in registry if (pack_dir(PACKS_FOLDER, name) / PACK_DB).is_file()]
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
    settings = SearchSettings(
        top=args.top or TOP, sentences=args.sentences or None, compress=args.compress, template=template
    )
    return Repl(built, active, settings, args).run()
