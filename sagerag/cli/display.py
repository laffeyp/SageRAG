"""What a person sees at a terminal.

The rules are the published ones: clig.dev (Command Line Interface Guidelines) for what goes
to a screen and what to a pipe, no-color.org for color, git's defaults for the pager.

- stdout is a terminal: passages and tables are formatted, and text longer than the screen
  goes through the pager.
- stdout is a pipe or a file: the commands print plain text, one record to a line where
  there are records.
- Progress, messages and errors go to stderr, so a pipe never carries them.

Text from a document is never read as Rich markup, and its control characters are removed
before it is drawn.
"""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import PurePath
from typing import Any, Final

from rich.console import Console, Group, JustifyMethod, RenderableType
from rich.markdown import Markdown
from rich.padding import Padding
from rich.status import Status
from rich.table import Table
from rich.text import Text
from rich.theme import Theme

from sagerag.document import PassageKind
from sagerag.ingestion.checking import Report, ranges
from sagerag.packs.store import IMAGE_MARK, FoundPassage, Page, PageUnit
from sagerag.retrieval.search import TraceKey
from sagerag.signals import Emit, Tag

LESS_VARIABLE = "LESS"
LESS_DEFAULTS = "FRX"
HF_HUB_VERBOSITY = "HF_HUB_VERBOSITY"
QUIET = "error"
TRANSFORMERS_VERBOSITY = "TRANSFORMERS_VERBOSITY"
PLURAL_ENDING = "s"
CODE_THEME = "ansi_dark"
DIM = "dim"
PACK_COLUMN = "PACK"
LEFT: Final = "left"
CHUNKS_COLUMN = "CHUNKS"
RIGHT: Final = "right"
BUILT_COLUMN = "BUILT"
FILE_COLUMN = "FILE"
PAGES_COLUMN = "PAGES"
BOOKMARKS_COLUMN = "BOOKMARKS"
LEVELS_COLUMN = "LEVELS"
CYAN = "cyan"
AND_BETWEEN = " and "
ERROR_PREFIX = "error: "
BLANK_LINES = "\\n{3,}"
BOLD = "bold"
QUERY_LABEL = "query  "
RETURNED_COLUMN = "RETURNED"
CHUNK_COLUMN = "CHUNK"
FUSED_COLUMN = "FUSED"
DISTANCE_COLUMN = "DISTANCE"
BM25_COLUMN = "BM25"
REL_PATH = "rel_path"
FIGURE_COUNT = "figure_count"
NOTE_COLUMN = "NOTE"
CONFIG_JSON = "config.json"
PASSAGE_NOUN = "passage"
BATCH_SIZE = "batch_size"
DOCUMENT_NOUN = "document"
CHUNK_NOUN = "chunk"
EXIT_CODE = "exit_code"
REASON = "reason"
MODEL = "model"
BUILT_COUNT = "built"
UNCHANGED_COUNT = "unchanged"
REMOVED_COUNT = "removed"
SKIPPED_COUNT = "skipped"
SOURCES_BUILT = "sources_built"
SOURCES_PREFIX = "sources_"
NONE = "none"
CHUNK_COUNT = "chunk_count"
ELAPSED_SECONDS = "elapsed_seconds"

MEASURE = 88  # widest line of prose; longer lines are hard to read
INDENT = 4
_THEME = Theme({f"markdown.h{n}": "bold" for n in range(1, 7)})
# Files the text reader takes as they are: a line break or an indent is the
# author's, not Markdown. Everything else reaches the pack as Markdown.
_PLAIN_SUFFIXES = {"", ".txt", ".text"}
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")

# What each downloaded part is, and its size in GB. Never a bare "model": to most people
# that means a chat AI.
PARTS = {
    "Qwen/Qwen3-Embedding-0.6B": ("embedding model", 1.2),
    "BAAI/bge-reranker-v2-m3": ("reranker", 2.3),
    "naver/xprovence-reranker-bgem3-v2": ("sentence pruner", 2.3),
}


def out() -> Console:
    return Console(theme=_THEME, highlight=False)


def err() -> Console:
    return Console(stderr=True, highlight=False)


def on_screen() -> bool:
    return out().is_terminal


def say(message: str, console: Console | None = None) -> None:
    """A message to the person, on stderr. While a spinner runs, pass its console,
    so the line goes above the spinner and not through it."""
    (console or err()).print(Text(message), soft_wrap=True)


def error(message: str, hint: str | None = None, console: Console | None = None) -> None:
    """`error: ...` on stderr, then what to do about it."""
    (console or err()).print(Text.assemble((ERROR_PREFIX, "bold red"), message), soft_wrap=True)
    if hint:
        say(hint, console)


def _count(n: int, thing: str) -> str:
    return f"{n} {thing}" + ("" if n == 1 else PLURAL_ENDING)


def _clean(text: str) -> str:
    text = text.replace("\r\n", "\n").replace(IMAGE_MARK, "")
    return re.sub(BLANK_LINES, "\n\n", _CONTROL.sub("", text)).strip("\n")


def _body(passage: FoundPassage) -> Text | Markdown:
    text = _clean(passage.text)
    plain = PurePath(passage.rel_path).suffix.lower() in _PLAIN_SUFFIXES
    if plain and passage.kind == PassageKind.PARAGRAPH:
        return Text(text)
    return Markdown(text, hyperlinks=False, code_theme=CODE_THEME)


def passages(pack_name: str, rows: list[FoundPassage]) -> Group:
    """One pack's passages: number and source, page and section, then the text."""
    if not rows:
        return Group(Text(f"No relevant passage found in {pack_name}."))
    head = Text.assemble((pack_name, BOLD), (f"  {_count(len(rows), PASSAGE_NOUN)}", DIM))
    parts: list[RenderableType] = [head, Text()]
    for n, row in enumerate(rows, 1):
        parts.append(Text.assemble((f"{n:>2}  ", "bold cyan"), (_clean(row.rel_path), "bold cyan")))
        place = [f"p.{row.page}"] if row.page is not None else ([f"part {row.part}"] if row.part is not None else [])
        place += [_clean(row.section)] if row.section else []
        if place:
            parts.append(Padding(Text(" · ".join(place), style=DIM), (0, 0, 0, INDENT)))
        parts += [Text(), Padding(_body(row), (0, 0, 0, INDENT)), Text()]
    return Group(*parts)


def page(p: Page) -> Group:
    """One page of a document: where it is, then its text."""
    place = f"p.{p.number} of {p.last}" if p.unit is PageUnit.PAGE else f"part {p.number} of {p.last}"
    return Group(
        Text(_clean(p.rel_path), style="bold cyan"),
        Text(place, style=DIM),
        Text(),
        _body(FoundPassage(p.text, p.rel_path)),
        Text(),
    )


def show_page(p: Page, *, pager: bool = True) -> None:
    _draw(page(p), MEASURE, pager=pager)


def show_passages(pack_name: str, rows: list[FoundPassage], *, pager: bool = True) -> None:
    """Draw passages on the screen, through the pager when they overflow it."""
    _draw(passages(pack_name, rows), MEASURE + INDENT, pager=pager)


def _draw(drawn: Group, width: int, *, pager: bool) -> None:
    console = out()
    width = min(console.width, width)
    if not (pager and sys.stdin.isatty()):
        console.print(drawn, width=width)
        return
    # git's default: quit if it fits on one screen, keep color, leave the text
    # on the screen afterwards. A LESS or PAGER the user has set is respected.
    os.environ.setdefault(LESS_VARIABLE, LESS_DEFAULTS)
    with console.pager(styles=True):
        console.print(drawn, width=width)


def _table(*columns: tuple[str, JustifyMethod]) -> Table:
    table = Table(box=None, pad_edge=False, padding=(0, 3, 0, 0), header_style=DIM)
    for name, justify in columns:
        table.add_column(name, justify=justify)
    return table


def show_packs(rows: list[tuple[str, str, str, str]]) -> None:
    """`rows` are (name, chunks, built, note)."""
    noted = any(r[3] for r in rows)
    note_column: list[tuple[str, JustifyMethod]] = [(NOTE_COLUMN, LEFT)] if noted else []
    table = _table((PACK_COLUMN, LEFT), (CHUNKS_COLUMN, RIGHT), (BUILT_COLUMN, LEFT), *note_column)
    for row in rows:
        table.add_row(*(Text(c) for c in (row if noted else row[:3])))
    out().print(table)


def show_check(reports: list[Report]) -> None:
    """Each file on a line, and under it what a person should look at."""
    table = _table(
        (FILE_COLUMN, LEFT),
        (PAGES_COLUMN, RIGHT),
        (BOOKMARKS_COLUMN, RIGHT),
        (LEVELS_COLUMN, RIGHT),
        ("INDEX LEFT OUT", LEFT),
    )
    for r in reports:
        blank = not r.pages
        table.add_row(
            Text(r.name, style=BOLD),
            "" if blank else str(r.pages),
            "" if blank else str(r.bookmarks),
            "" if blank else str(r.depth),
            f"p.{ranges(r.left_out)}" if r.left_out else "",
        )
    out().print(table)
    for r in reports:
        if r.notes:
            out().print()
            out().print(Text(r.name, style=BOLD))
            for note in r.notes:
                out().print(Padding(Text(note), (0, 0, 0, 2)))


def show_trace(trace: Mapping[str, Any]) -> None:
    """One row per chunk the last retrieve looked at: returned chunks first, then
    the rest in fused order, then those the fusion cut."""
    console = out()
    console.print(Text.assemble((QUERY_LABEL, DIM), trace.get(TraceKey.QUERY, "")))
    for p in trace.get(TraceKey.PACKS, []):
        dense = {d[TraceKey.ID]: d for d in p.get(TraceKey.DENSE, [])}
        keyword = {k[TraceKey.ID]: k for k in p.get(TraceKey.KEYWORD, [])}
        fused = {f[TraceKey.ID]: f for f in p.get(TraceKey.FUSED, [])}
        returned = {cid: n for n, cid in enumerate(p.get(TraceKey.RETURNED, []), 1)}
        table = _table(
            (RETURNED_COLUMN, RIGHT),
            (CHUNK_COLUMN, RIGHT),
            (FUSED_COLUMN, RIGHT),
            ("DENSE RANK", RIGHT),
            (DISTANCE_COLUMN, RIGHT),
            ("KEYWORD RANK", RIGHT),
            (BM25_COLUMN, RIGHT),
        )
        for cid in dict.fromkeys([*returned, *fused, *dense, *keyword]):
            d, k, f = dense.get(cid), keyword.get(cid), fused.get(cid)
            table.add_row(
                str(returned.get(cid, "")),
                str(cid),
                f"{f[TraceKey.SCORE]:.4f}" if f else "",
                str(d[TraceKey.RANK]) if d else "",
                f"{d[TraceKey.DISTANCE]:.4f}" if d else "",
                str(k[TraceKey.RANK]) if k else "",
                f"{k[TraceKey.BM25]:.2f}" if k else "",
                style="" if cid in returned else DIM,
            )
        console.print()
        console.print(Text(p.get(TraceKey.PACK_NAME, "?"), style=BOLD))
        console.print(table)


def show_commands(rows: list[tuple[str, str]], *, console: Console | None = None) -> None:
    """Two aligned columns: what to type, what it does."""
    grid = Table.grid(padding=(0, 3, 0, 0))
    grid.add_column(no_wrap=True, style=CYAN)
    grid.add_column()
    for typed, does in rows:
        grid.add_row(Text(typed), Text(does))
    (console or out()).print(Padding(grid, (0, 0, 0, 2)))


@contextmanager
def working(message: str) -> Iterator[Status]:
    """A spinner on stderr while something runs; silent when stderr is not a terminal."""
    with err().status(Text(message)) as status:
        yield status


def missing_parts(*names: str) -> list[str]:
    """Those of `names` that are not on this computer yet."""
    try:
        # Not at the top: it takes a third of a second, which every command would pay.
        from huggingface_hub import try_to_load_from_cache
    except ImportError:
        return []  # the loader reports what is missing
    return [n for n in names if not isinstance(try_to_load_from_cache(n, CONFIG_JSON), str)]


def quiet_libraries(*, downloading: bool = False) -> None:
    """Hide the login warning and the bar Hugging Face prints at every start. While a part
    is being downloaded its bar stays, since that takes minutes."""
    os.environ.setdefault(HF_HUB_VERBOSITY, QUIET)
    os.environ.setdefault(TRANSFORMERS_VERBOSITY, QUIET)
    try:
        from huggingface_hub.utils import enable_progress_bars  # type: ignore[attr-defined]  # its __all__ is made at run time
        from transformers.utils import logging as hf_logging

        # Turns the download bars off as well.
        hf_logging.disable_progress_bar()  # type: ignore[no-untyped-call]  # transformers does not type it
        if downloading:
            enable_progress_bars()
    except ImportError:
        pass


@contextmanager
def starting(*names: str) -> Iterator[None]:
    """Load the parts of search named, saying what is downloaded if any has to be."""
    kinds = AND_BETWEEN.join(PARTS.get(n, (n, None))[0] for n in names)
    missing = missing_parts(*names)
    quiet_libraries(downloading=bool(missing))
    if not missing:
        with working(f"Loading {kinds}"):
            yield
        return
    say("Downloading, once:")
    for name in missing:
        kind, size = PARTS.get(name, ("embedding model", None))
        say(f"  {kind:<18}{name.split('/')[-1]:<30}{f'{size} GB' if size else ''}".rstrip())
    yield


class BuildProgress:
    """Follows a build through its signals: a live line while it runs, a line for
    each file skipped, and one line at the end. Passes every signal on to `emit`."""

    def __init__(self, emit: Emit, name: str, status: Status | None = None) -> None:
        self._emit, self._name, self._status = emit, name, status
        self._console = status.console if status is not None else None
        self._file, self._figures, self._done, self._embedded, self._read = "", 0, 0, 0, 0
        self._cannot_embed = False
        self._now("reading documents")

    def _now(self, doing: str) -> None:
        if self._status is not None:
            self._status.update(Text(f"{self._name}: {doing}"))

    def __call__(self, tag: str, **p: Any) -> object:  # noqa: ANN401 - a signal's fields, which differ by tag
        result = self._emit(tag, **p)
        if tag == Tag.SOURCE_EXTRACTED:
            self._file, self._figures, self._done = p[REL_PATH], p[FIGURE_COUNT], 0
            self._read += 1
            self._now(f"{self._file}")
        elif tag in (Tag.FIGURE_CAPTIONED, Tag.FIGURE_UNCAPTIONED):
            self._done += 1
            self._now(f"{self._file}, figure {self._done} of {self._figures}")
        elif tag == Tag.SOURCE_SKIPPED:
            say(f"skipped {p[REL_PATH]} ({p[REASON].replace('_', ' ')})", self._console)
        elif tag == Tag.EMBED_BATCH_RETURNED:
            self._embedded += p[BATCH_SIZE]
            self._now(f"{_count(self._read, DOCUMENT_NOUN)} read, {_count(self._embedded, CHUNK_NOUN)} embedded")
        elif tag == Tag.EMBED_FAILED:
            self._cannot_embed = True
            error(f"cannot embed with {p[MODEL]}: {p[REASON]}", console=self._console)
        elif tag == Tag.BUILD_COMPLETE:
            if p[EXIT_CODE] == 1:
                hint = None if self._cannot_embed else "no text was found in its folder"
                if p[SOURCES_BUILT] > 1 and self._cannot_embed:
                    hint = "what was finished is kept; the next build goes on from it"
                error(f"{self._name} was not built", hint, console=self._console)
            else:
                counts = [
                    f"{p[SOURCES_PREFIX + k]} {k}"
                    for k in (BUILT_COUNT, UNCHANGED_COUNT, REMOVED_COUNT, SKIPPED_COUNT)
                    if p[SOURCES_PREFIX + k]
                ]
                say(
                    f"{self._name}: {_count(p[CHUNK_COUNT], CHUNK_NOUN)}; documents: {', '.join(counts) or NONE}; "
                    f"{_duration(p[ELAPSED_SECONDS])}",
                    self._console,
                )
        return result


def _duration(seconds: float) -> str:
    whole = round(seconds)
    return f"{seconds:.1f}s" if whole < 10 else f"{whole}s" if whole < 60 else f"{whole // 60}m {whole % 60}s"
