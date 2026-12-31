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

from sagerag.ingestion.chunking import _FENCE_RE, _HEADING_RE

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
    out, fence, pos = [], None, 0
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


def title_paths(markdown: str, page_map, outline) -> list[tuple[int, tuple[str, ...]]]:
    """Breakpoints (offset, title path), ascending: the path holds from its offset
    to the next. `page_map` and `outline` are ExtractResult's."""
    headings = _headings(markdown)
    recurring = {k for k, n in Counter(_key(t) for _, t in headings).items() if n >= RECURS}
    events = sorted(
        [(o, 1, t) for o, t in headings] + [(o, 0, p) for o, p in page_map or []], key=lambda e: (e[0], e[1])
    )
    out: list[tuple[int, tuple[str, ...]]] = []
    stack: list[tuple[int, str]] = []  # the outline entries now open
    nxt = 0  # the first outline entry not yet reached
    page = 0
    numbered = topic = kind = None  # the last heading of each sort still open
    topic_page = 0  # the page of the newest of the first two

    def reach(i: int) -> None:
        nonlocal nxt
        for level, title, _ in outline[nxt : i + 1]:
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, title))
        nxt = i + 1

    for offset, is_heading, value in events:
        if not is_heading:
            page = value
            passed = nxt
            while passed < len(outline) and outline[passed][2] < page:
                passed += 1
            if passed > nxt:
                began = outline[passed - 1][2]
                reach(passed - 1)
                if topic_page < began:  # the topic belongs to an entry now closed
                    numbered = topic = kind = None
        else:
            hit = next(
                (i for i in range(nxt, len(outline)) if abs(outline[i][2] - page) <= 1 and _same(outline[i][1], value)),
                None,
            )
            if hit is not None:
                reach(hit)
                numbered = topic = kind = None
                topic_page = page
            elif _NUMBERED.match(value):
                numbered, topic, kind, topic_page = value, None, None, page
            elif _key(value) in recurring:
                kind = value
            else:
                topic, kind, topic_page = value, None, page
        path: list[str] = []
        for title in [t for _, t in stack] + [numbered, topic, kind]:
            if title and not (path and _key(path[-1]) == _key(title)):
                path.append(title)
        if not out or out[-1][1] != tuple(path):
            out.append((offset, tuple(path)))
    return out


def path_at(paths, offset: int) -> tuple[str, ...]:
    """The title path at `offset` ('()' before the first)."""
    i = bisect_right(paths, offset, key=lambda p: p[0]) - 1
    return paths[i][1] if i >= 0 else ()


def is_toc_like(text: str) -> bool:
    """True when a chunk is contents-page boilerplate: runs of dot leaders."""
    return len(_DOT_LEADER.findall(text)) >= 3


def is_page_list(text: str) -> bool:
    """True when most lines of a chunk end in a page number: a contents list without
    dot leaders, or a back index."""
    lines = [l for l in text.splitlines() if l.strip()]
    ends = sum(bool(_ENDS_IN_PAGE.search(l)) for l in lines)
    return ends >= 8 and ends >= 0.6 * len(lines)


def _at_front(page: int, last_page: int) -> bool:
    return page <= 0.1 * last_page + 10


def _at_back(page: int, last_page: int) -> bool:
    return page >= 0.75 * last_page


def at_an_end(page: int | None, last_page: int | None) -> bool:
    """True near the front or the back of a book, where contents and index are; a
    numbered list in the middle is the book. True when there are no pages to tell by."""
    return page is None or not last_page or _at_front(page, last_page) or _at_back(page, last_page)


def in_contents_or_index(path, page: int | None, last_page: int | None) -> bool:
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


def index_pages(outline, last_page: int) -> frozenset[int]:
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


def _is_front_or_back(text: str, path, page, last_page) -> bool:
    """True for a contents page or a back index: it names every topic and explains none."""
    if is_toc_like(text) or in_contents_or_index(path, page, last_page):
        return True
    return is_page_list(text) and at_an_end(page, last_page)


def _page_start(result, page) -> int:
    """Where `page` begins in the Markdown: the start of the last page at or before it."""
    return max((o for o, p in result.page_map or [] if p <= (page or 0)), default=0)


def _table_offset(result, table) -> int:
    """Where in the Markdown a lifted table stood: its page's start, plus the text of
    that page before it."""
    start = _page_start(result, table.page)
    page = dict(result.pages).get(table.page, "")
    at = page.find(table.text)
    before = page[:at] if at > 0 else ""
    for other in result.tables:
        if other.page == table.page:
            before = before.replace(other.text + "\n\n", "")
    return start + len(before)
