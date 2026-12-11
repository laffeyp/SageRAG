"""chunking.py -- pure heading-aware chunking (spec section 3).

Per WORKING_AGREEMENT.md canonical home registry: the chunker and token
counting live here. Pure function; no I/O, no signal emission. The build
pipeline emits SOURCE_CHUNKED when it calls chunk_document.

Decisions recorded here (sprint 003):

- Token counting: tiktoken `cl100k_base` via `tiktoken.get_encoding`, counted
  with `len(enc.encode(s, disallowed_special=()))`. Special-token strings in
  user text are counted as ordinary text rather than raising.
- Section path separator: " > " (spec example "Architecture > Principles").
  The path is the stack of enclosing ATX headings; a heading of level L pops
  every stack entry of level >= L, then pushes itself. Skipped levels are
  allowed ("# A" then "### B" gives "A > B"). Text before the first heading
  has section None. `#` lines inside ``` or ~~~ fences are not headings.
- Heading lines are not part of chunk text; they live in `section`. A section
  with no body text yields no chunk.
- Paragraph: a run of non-blank lines; a blank line (only spaces/tabs) ends
  it. Paragraph spans exclude surrounding blank lines.
- Sentence rule (no NLP dependency): split after `.`, `!` or `?` that is
  followed by whitespace. "e.g. foo" therefore splits; accepted.
- Every chunk is the contiguous slice `text[char_start:char_end]`, so the
  overlap is real source text taken from the previous chunk of the same
  section. Overlap never crosses a section boundary.
- Overlap is `round(overlap * target_tokens)` trailing tokens of the previous
  chunk, trimmed (down to 0) when the next piece plus the overlap would exceed
  `target_tokens`. Chunks therefore never exceed `target_tokens`.
- A sentence longer than `target_tokens` is cut into disjoint hard windows of
  `target_tokens` tokens (no overlap inside the window run); each window is
  then packed like any other piece. So no returned chunk exceeds the limit.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

import tiktoken

SECTION_SEP = " > "

_HEADING_RE = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$")
_FENCE_RE = re.compile(r"^ {0,3}(```|~~~)")
_SENTENCE_END_RE = re.compile(r"(?<=[.!?])\s+")

Span = tuple[int, int]


@dataclass(frozen=True)
class Chunk:
    text: str
    char_start: int
    char_end: int
    section: str | None


@lru_cache(maxsize=1)
def _enc() -> tiktoken.Encoding:
    return tiktoken.get_encoding("cl100k_base")


def count_tokens(s: str) -> int:
    return len(_enc().encode(s, disallowed_special=()))


def _token_char_starts(s: str) -> list[int]:
    """Char offset in `s` at which each cl100k_base token begins."""
    _, offsets = _enc().decode_with_offsets(_enc().encode(s, disallowed_special=()))
    return [min(max(o, 0), len(s)) for o in offsets]


class _Cl100kTokenizer:
    """Default chunk tokenizer: OpenAI cl100k_base, via the functions above.

    A chunk tokenizer is any object with `count(s) -> int` and
    `char_starts(s) -> list[int]` (the char offset where each token begins).
    The build passes the embedder's own tokenizer so a chunk's token budget is
    counted in the model that will embed it; with none given the chunker falls
    back to this, preserving the pre-profile behavior and the pure-function tests.
    """

    name = "cl100k_base"

    def count(self, s: str) -> int:
        return count_tokens(s)

    def char_starts(self, s: str) -> list[int]:
        return _token_char_starts(s)


def _scan(text: str, markdown: bool) -> list[tuple[str | None, list[Span]]]:
    """Walk lines once; return (section, paragraph spans) per section."""
    sections: list[tuple[str | None, list[Span]]] = [(None, [])]
    stack: list[tuple[int, str]] = []
    fence: str | None = None
    para_start: int | None = None
    para_end = 0
    pos = 0

    def close_para() -> None:
        nonlocal para_start
        if para_start is not None:
            sections[-1][1].append((para_start, para_end))
            para_start = None

    for line in text.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        line_start = pos
        pos += len(line)
        if markdown:
            fm = _FENCE_RE.match(body)
            if fm:
                if fence is None:
                    fence = fm.group(1)
                elif fm.group(1) == fence:
                    fence = None
            elif fence is None:
                hm = _HEADING_RE.match(body)
                if hm:
                    close_para()
                    level = len(hm.group(1))
                    title = (hm.group(2) or "").strip()
                    while stack and stack[-1][0] >= level:
                        stack.pop()
                    stack.append((level, title))
                    path = SECTION_SEP.join(t for _, t in stack if t)
                    sections.append((path or None, []))
                    continue
        if body.strip() == "":
            close_para()
        else:
            if para_start is None:
                para_start = line_start
            para_end = line_start + len(body)
    close_para()
    return sections


def _sentence_spans(text: str, span: Span) -> list[Span]:
    s, e = span
    out: list[Span] = []
    start = s
    for m in _SENTENCE_END_RE.finditer(text, s, e):
        if m.start() > start:
            out.append((start, m.start()))
        start = m.end()
    if start < e:
        out.append((start, e))
    return out


def _window_spans(text: str, span: Span, target: int, tokenizer) -> list[Span]:
    """Hard split of one over-long sentence into windows of `target` tokens."""
    s, e = span
    starts = tokenizer.char_starts(text[s:e])
    out: list[Span] = []
    for i in range(0, len(starts), target):
        a = s + starts[i]
        b = s + (starts[i + target] if i + target < len(starts) else e - s)
        if b > a:
            out.append((a, b))
    return out


def _pieces(text: str, para: Span, target: int, tokenizer) -> list[Span]:
    """Paragraph -> packable pieces, each <= target tokens."""
    if tokenizer.count(text[para[0]:para[1]]) <= target:
        return [para]
    out: list[Span] = []
    for sent in _sentence_spans(text, para):
        if tokenizer.count(text[sent[0]:sent[1]]) <= target:
            out.append(sent)
        else:
            out.extend(_window_spans(text, sent, target, tokenizer))
    return out


def _overlap_start(text: str, cur: Span, nxt: Span, n_ov: int, target: int, tokenizer) -> int:
    """Largest-overlap start offset such that text[start:nxt_end] <= target."""
    if n_ov <= 0:
        return nxt[0]
    offs = tokenizer.char_starts(text[cur[0]:cur[1]])
    hi = min(n_ov, len(offs) - 1)
    lo = 0  # k=0 always fits: the next piece alone is <= target
    while lo < hi:
        mid = (lo + hi + 1) // 2
        cand = cur[0] + offs[len(offs) - mid]
        if tokenizer.count(text[cand:nxt[1]]) <= target:
            lo = mid
        else:
            hi = mid - 1
    return nxt[0] if lo == 0 else cur[0] + offs[len(offs) - lo]


def _pack(text: str, pieces: list[Span], target: int, n_ov: int, section: str | None, tokenizer) -> list[Chunk]:
    chunks: list[Chunk] = []
    cur: Span | None = None  # span of the chunk being built
    for piece in pieces:
        if cur is None:
            cur = piece
            continue
        if tokenizer.count(text[cur[0]:piece[1]]) <= target:
            cur = (cur[0], piece[1])
            continue
        chunks.append(Chunk(text[cur[0]:cur[1]], cur[0], cur[1], section))
        start = _overlap_start(text, cur, piece, n_ov, target, tokenizer)
        cur = (start, piece[1])
    if cur is not None:
        chunks.append(Chunk(text[cur[0]:cur[1]], cur[0], cur[1], section))
    return chunks


def chunk_document(
    text: str,
    *,
    target_tokens: int,
    overlap: float = 0.15,
    markdown: bool = True,
    tokenizer=None,
) -> list[Chunk]:
    """Split `text` into chunks of at most `target_tokens` tokens.

    Tokens are counted by `tokenizer` (any object with `count` and
    `char_starts`); with none given, cl100k_base, which keeps the pre-profile
    behavior. The build passes the embedder's own tokenizer.
    """
    if target_tokens < 1:
        raise ValueError(f"target_tokens must be >= 1, got {target_tokens}")
    if not 0 <= overlap < 1:
        raise ValueError(f"overlap must be in [0, 1), got {overlap}")
    tokenizer = tokenizer or _Cl100kTokenizer()
    n_ov = round(overlap * target_tokens)
    chunks: list[Chunk] = []
    for section, paras in _scan(text, markdown):
        pieces: list[Span] = []
        for para in paras:
            pieces.extend(_pieces(text, para, target_tokens, tokenizer))
        chunks.extend(_pack(text, pieces, target_tokens, n_ov, section if markdown else None, tokenizer))
    return chunks
