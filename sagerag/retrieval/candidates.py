"""The keyword query, and joining two ranked lists into one."""

from __future__ import annotations

import re

from sagerag.packs.store import Candidate

ANY_OF = " OR "

_TOKEN_RE = re.compile(r"\w+", re.UNICODE)
# Common English words carry no retrieval signal; ORing them into the FTS match
# pulls in any chunk that happens to share one, which RRF then floats. Dropped
# before building the match. (unicode61, the FTS5 default tokenizer on
# fts_chunks, removes no stopwords of its own.)
_STOPWORDS = frozenset(
    "a an and or but the this that these those of to in on at for with by as from "
    "into out up down over under is are was were be been being am it its it's they "
    "them their he she we you your i me my our us do does did done how what when "
    "where which who whom why whose can could should would will shall may might "
    "must not no so if then than there here about then also more most some any each "
    "between within without".split()
)


def fts_query(query: str) -> str:
    """Rewrite a raw query as a safe FTS5 MATCH string: `"tok1" OR "tok2" ...`.

    Tokens are the `\\w+` runs of the query, so hyphens, quotes, parentheses,
    and the operators AND/OR/NOT/NEAR become plain quoted terms. Stopwords are
    dropped so the match rides on content terms; if every token is a stopword,
    all tokens are kept (better a noisy match than none). OR makes any content
    token match; bm25 ranks multi-token hits higher. Empty string if the query
    has no word tokens.
    """
    toks = _TOKEN_RE.findall(query)
    content = [t for t in toks if t.lower() not in _STOPWORDS]
    use = content or toks
    return ANY_OF.join(f'"{t}"' for t in use)


def _keyword(conn, query: str, k: int) -> list[Candidate]:
    match = fts_query(query)
    if not match:
        return []
    rows = conn.execute(
        "SELECT rowid, bm25(fts_chunks) AS s FROM fts_chunks WHERE fts_chunks MATCH ? ORDER BY s LIMIT ?",
        (match, k),
    ).fetchall()
    return [Candidate(rowid, rank, bm25) for rank, (rowid, bm25) in enumerate(rows, 1)]


def _fuse(dense: list[Candidate], keyword: list[Candidate], rrf_k: int) -> list[Candidate]:
    """Both lists as one, by reciprocal rank. A tie goes to the lower id."""
    scores: dict[int, float] = {}
    for found in (*dense, *keyword):
        scores[found.id] = scores.get(found.id, 0.0) + 1.0 / (rrf_k + found.rank)
    ordered = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    return [Candidate(chunk_id, rank, score) for rank, (chunk_id, score) in enumerate(ordered, 1)]
