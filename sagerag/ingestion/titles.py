"""Where a passage sits in its book, and which passages are contents or index.

Used with `structure="own"`. `title_paths` gives the title path at every point of the
Markdown: the entries of the PDF's own outline that the point falls under, then the point's
own heading. Docling gives nearly every heading the same level, so the nearest heading alone
says "How It Works" and not of what. Three things supply the rest:

- The outline (the PDF's bookmarks) has the parts, chapters and sections with
  their pages. A heading that matches an entry on its page moves to that entry;
  otherwise an entry takes effect once its page has passed.
- A numbered heading ("5.2 Circuit Breaker") outranks the unnumbered ones after it.
- A heading whose words recur through the book ("Motivation", "Mechanics") is a
  subheading of the last heading that does not recur. This is all there is to go
  on when a PDF has no outline.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from collections import Counter
from collections.abc import Sequence

from sagerag.document import ExtractResult, Passage
from sagerag.ingestion.chunking import _FENCE_RE, _HEADING_RE

TitlePaths = list[tuple[int, tuple[str, ...]]]  # (offset, title path), as `title_paths` gives them

NOT_LETTERS = "[^a-z0-9]+"
_NUMBERED = re.compile(r"\d+(?:\.\d+)+\.?\s+\S")
RECURS = 3  # a heading seen this many times is a kind of section, not a topic
_CONTENTS = {"contents", "tableofcontents", "briefcontents", "detailedcontents", "contentsataglance"}
_INDEX = {"index", "subjectindex"}
# A contents page extracts as dot-leader runs before page numbers ("5.2 Circuit
# Breaker . . . . . 115"). Indexed as a chunk, such a page ranks as an answer because
# it names the topic. The page number after the dots is what marks it: prose that
# trails off ("a feasible so....") has the dots alone.
_DOT_LEADER = re.compile(r"(?:\.\s*){4,}[|\s]*\d")
# A line of a contents list or an index: words, then page numbers set off by space or
# a comma ("Omit needless words   24", "caching, 12, 83-86").
_ENDS_IN_PAGE = re.compile(r"[A-Za-z).’'”\"\d](?:\s*,\s*|\s{2,}|(?<=\D)\s)\d{1,4}(?:\s*[-–,]\s*\d{1,4})*\s*$")


def _key(title: str) -> str:
    return re.sub(NOT_LETTERS, "", title.casefold())


def _same(a: str, b: str) -> bool:
    a, b = _key(a), _key(b)
    return bool(a and b) and (a == b or (min(len(a), len(b)) >= 5 and (a in b or b in a)))


def _headings(markdown: str) -> list[tuple[int, str]]:
    """(offset, title) of every ATX heading outside a code fence."""
    out: list[tuple[int, str]] = []
    fence: str | None = None
    pos = 0
    for line in markdown.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        mark = _FENCE_RE.match(body)
        if mark:
            fence = mark.group(1) if fence is None else (None if mark.group(1) == fence else fence)
        elif fence is None and (hm := _HEADING_RE.match(body)):
            title = " ".join((hm.group(2) or "").split())
            if title:
                out.append((pos, title))
        pos += len(line)
    return out


class _OpenTitles:
    """What stands over the point reached in the Markdown: the outline entries now open, and the
    headings met since the newest of them."""

    def __init__(self, outline: list[tuple[int, str, int]], recurring: set[str]) -> None:
        self._outline = outline
        self._recurring = recurring  # the headings that are a kind of section
        self._entries: list[tuple[int, str]] = []  # (level, title) of the outline entries now open
        self._next = 0  # the first outline entry not yet reached
        self._page = 0
        # The last heading of each sort still open.
        self._numbered: str | None = None
        self._topic: str | None = None
        self._kind: str | None = None
        self._topic_page = 0  # the page of the newest of the first two

    def turn_to(self, page: int) -> None:
        """Open the outline entries whose pages have passed."""
        self._page = page
        passed = self._next
        while passed < len(self._outline) and self._outline[passed][2] < page:
            passed += 1
        if passed > self._next:
            began = self._outline[passed - 1][2]
            self._reach(passed - 1)
            if self._topic_page < began:  # the topic belongs to an entry now closed
                self._close_headings()

    def meet(self, heading: str) -> None:
        """Take up a heading of the Markdown."""
        entry = self._entry_named(heading)
        if entry is not None:
            self._reach(entry)
            self._close_headings()
            self._topic_page = self._page
        elif _NUMBERED.match(heading):
            self._numbered, self._topic, self._kind, self._topic_page = heading, None, None, self._page
        elif _key(heading) in self._recurring:
            self._kind = heading
        else:
            self._topic, self._kind, self._topic_page = heading, None, self._page

    def path(self) -> tuple[str, ...]:
        """The titles now open, outermost first, without one that repeats the title before it."""
        path: list[str] = []
        for title in [t for _, t in self._entries] + [self._numbered, self._topic, self._kind]:
            if title and not (path and _key(path[-1]) == _key(title)):
                path.append(title)
        return tuple(path)

    def _entry_named(self, heading: str) -> int | None:
        """The outline entry not yet reached that `heading` is, on its page or the next."""
        return next(
            (
                i
                for i in range(self._next, len(self._outline))
                if abs(self._outline[i][2] - self._page) <= 1 and _same(self._outline[i][1], heading)
            ),
            None,
        )

    def _reach(self, entry: int) -> None:
        """Open each outline entry up to `entry`, closing those at its level or below."""
        for level, title, _ in self._outline[self._next : entry + 1]:
            while self._entries and self._entries[-1][0] >= level:
                self._entries.pop()
            self._entries.append((level, title))
        self._next = entry + 1

    def _close_headings(self) -> None:
        self._numbered = self._topic = self._kind = None


def _recurring(headings: list[tuple[int, str]]) -> set[str]:
    return {key for key, count in Counter(_key(title) for _, title in headings).items() if count >= RECURS}


def _in_reading_order(
    headings: list[tuple[int, str]], page_map: list[tuple[int, int]]
) -> list[tuple[int, int | str]]:
    """(offset, a page's number or a heading's title); where both start at one offset, the page first."""
    pages: list[tuple[int, int | str]] = list(page_map)
    return sorted(pages + list(headings), key=lambda event: (event[0], isinstance(event[1], str)))


def title_paths(
    markdown: str, page_map: list[tuple[int, int]] | None, outline: list[tuple[int, str, int]]
) -> TitlePaths:
    """Breakpoints (offset, title path), ascending: the path holds from its offset
    to the next. `page_map` and `outline` are ExtractResult's."""
    headings = _headings(markdown)
    titles = _OpenTitles(outline, _recurring(headings))
    out: TitlePaths = []
    for offset, event in _in_reading_order(headings, page_map or []):
        if isinstance(event, int):
            titles.turn_to(event)
        else:
            titles.meet(event)
        path = titles.path()
        if not out or out[-1][1] != path:
            out.append((offset, path))
    return out


def path_at(paths: TitlePaths, offset: int) -> tuple[str, ...]:
    """The title path at `offset` ('()' before the first)."""
    i = bisect_right(paths, offset, key=lambda p: p[0]) - 1
    return paths[i][1] if i >= 0 else ()


def is_toc_like(text: str) -> bool:
    """True when a chunk is contents-page boilerplate: runs of dot leaders."""
    return len(_DOT_LEADER.findall(text)) >= 3


def is_page_list(text: str) -> bool:
    """True when most lines of a chunk end in a page number: a contents list without
    dot leaders, or a back index."""
    lines = [line for line in text.splitlines() if line.strip()]
    ends = sum(bool(_ENDS_IN_PAGE.search(line)) for line in lines)
    return ends >= 8 and ends >= 0.6 * len(lines)


def _at_front(page: int, last_page: int) -> bool:
    return page <= 0.1 * last_page + 10


def _at_back(page: int, last_page: int) -> bool:
    return page >= 0.75 * last_page


def at_an_end(page: int | None, last_page: int | None) -> bool:
    """True near the front or the back of a book, where contents and index are; a
    numbered list in the middle is the book. True when there are no pages to tell by."""
    return page is None or not last_page or _at_front(page, last_page) or _at_back(page, last_page)


def in_contents_or_index(path: Sequence[str], page: int | None, last_page: int | None) -> bool:
    """True inside an index near the back, or directly under a Contents heading near the
    front. Directly: a book with few bookmarks can file its first chapter under Contents."""
    if page is None or not last_page or not path:
        return False
    return bool(
        (is_contents(path[-1]) and _at_front(page, last_page))
        or ({_key(t) for t in path} & _INDEX and _at_back(page, last_page))
    )


def is_contents(title: str) -> bool:
    return _key(title) in _CONTENTS


def index_pages(outline: list[tuple[int, str, int]], last_page: int) -> frozenset[int]:
    """The pages of the back index, by the PDF's own bookmarks: from the entry to the page
    before the next entry at its level or above. Contents pages are not found this way: a
    bookmark says where a section begins, and in a book with few of them the next one can be
    a chapter late."""
    pages: set[int] = set()
    for i, (level, title, page) in enumerate(outline):
        if _key(title) in _INDEX and _at_back(page, last_page):
            end = next((p for lv, _, p in outline[i + 1 :] if lv <= level), last_page + 1)
            pages.update(range(page, max(end, page + 1)))
    return frozenset(pages)


def _is_front_or_back(text: str, path: Sequence[str], page: int | None, last_page: int | None) -> bool:
    """True for a contents page or a back index: it names every topic and explains none."""
    if is_toc_like(text) or in_contents_or_index(path, page, last_page):
        return True
    return is_page_list(text) and at_an_end(page, last_page)


def _page_start(result: ExtractResult, page: int | None) -> int:
    """Where `page` begins in the Markdown: the start of the last page at or before it."""
    return max((o for o, p in result.page_map or [] if p <= (page or 0)), default=0)


def _table_offset(result: ExtractResult, table: Passage) -> int:
    """Where in the Markdown a lifted table stood: its page's start, plus the text of
    that page before it."""
    start = _page_start(result, table.page)
    page = dict(result.pages).get(table.page or 0, "")
    at = page.find(table.text)
    before = page[:at] if at > 0 else ""
    for other in result.tables:
        if other.page == table.page:
            before = before.replace(other.text + "\n\n", "")
    return start + len(before)
