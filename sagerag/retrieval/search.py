"""Searching packs for the passages that match a query.

For each pack: embed the query, find candidates by vector and by keyword, fuse the two lists
by reciprocal rank, put the best first with the reranker, shorten them if asked, and set them
into the template. The last search is written to `last_trace.json`.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field, replace
from enum import StrEnum
from pathlib import Path

from sagerag.document import ENCODING
from sagerag.inference.embedding import embedder_for
from sagerag.inference.pruning import cap_sentences
from sagerag.packs.registry import (
    DENSE_K,
    KEYWORD_K,
    PACK_DB,
    RRF_K,
    TOP,
    PackInfo,
    is_built,
)
from sagerag.packs.schema import connect
from sagerag.packs.store import FoundPassage, _dense, _fetch
from sagerag.retrieval.candidates import _fuse, _keyword
from sagerag.retrieval.presentation import BLOCK_KIND, fill_template, load_template
from sagerag.signals import Tag

LAST_TRACE = "last_trace.json"


class TraceKey(StrEnum):
    """The keys of `last_trace.json`."""

    QUERY = "query"
    PACKS = "packs"
    PACK_NAME = "pack_name"
    DENSE = "dense"
    KEYWORD = "keyword"
    FUSED = "fused"
    RETURNED = "returned"
    ID = "id"
    RANK = "rank"
    DISTANCE = "distance"
    BM25 = "bm25"
    SCORE = "score"


@dataclass
class PackResult:
    pack_name: str
    block_kind: str
    rows: list[FoundPassage] = field(default_factory=list)  # best first


@dataclass
class RetrieveResult:
    blocks: list[str] = field(default_factory=list)
    packs: list[PackResult] = field(default_factory=list)
    trace_path: str = ""


def retrieve(
    pack_dirs,
    query,
    *,
    emit,
    embedder=None,
    reranker=None,
    compressor=None,
    max_sentences=None,
    template=None,
    trace_path=LAST_TRACE,
    dense_k=DENSE_K,
    keyword_k=KEYWORD_K,
    rrf_k=RRF_K,
    rerank_k=30,
    rerank_min_score=None,
    compress_min_score=None,
    top_m=TOP,
) -> RetrieveResult:
    """Search each pack by the query and return one filled template per pack.

    `template` is template text (see presentation.load_template); None means the
    default commentary template.
    """
    if template is None:
        template = load_template()
    started = time.monotonic()
    dirs = [Path(d) for d in pack_dirs]
    result = RetrieveResult(trace_path=str(trace_path))
    names = []
    for d in dirs:
        name = d.name
        if is_built(d):
            try:
                name = PackInfo.read(d).name
            except (OSError, ValueError):
                pass
        names.append(name)
    emit(Tag.QUERY_RECEIVED, query_chars=len(query), packs=names)

    trace = {TraceKey.QUERY: query, TraceKey.PACKS: []}
    built = [d for d in dirs if is_built(d)]

    for d in built:
        info = PackInfo.read(d)
        pack_name, pack_dim = info.name, info.embedding_dim
        model = embedder.model if embedder is not None else info.embedding_model
        try:
            emb = embedder if embedder is not None else embedder_for(info.embedding_adapter, info.embedding_model)
            model = emb.model
            qvec = emb.embed_query(query)
            if pack_dim is not None and len(qvec) != pack_dim:
                raise ValueError(f"query dim {len(qvec)} != pack dim {pack_dim}")
        except Exception as exc:  # embedder is injected or remote; any failure skips this pack
            emit(
                Tag.QUERY_EMBED_FAILED,
                pack_name=pack_name,
                reason=f"{type(exc).__name__}: {exc}"[:300],
                model=str(model),
            )
            continue
        emit(Tag.QUERY_EMBEDDED, dim=len(qvec), model=model)

        conn = connect(d / PACK_DB)
        try:
            dense = _dense(conn, qvec, dense_k)
            emit(Tag.DENSE_RANKED, pack_name=pack_name, candidate_count=len(dense))
            keyword = _keyword(conn, query, keyword_k)
            emit(Tag.KEYWORD_RANKED, pack_name=pack_name, candidate_count=len(keyword))
            fused_all = _fuse(dense, keyword, rrf_k)
            # With a reranker, fetch a wider candidate pool (rerank_k) and let the
            # cross-encoder pick the final top_m; without one, RRF's top_m stands.
            cut = rerank_k if reranker is not None else top_m
            fused = fused_all[:cut]
            emit(Tag.RESULTS_FUSED, pack_name=pack_name, fused_count=len(fused_all), top_m=top_m)
            rows = _fetch(conn, fused)
            if reranker is not None and rows:
                # The reranker reads what was indexed: the title path, then the passage.
                scores = reranker(query, [f"{r.title}\n{r.text}" if r.title else r.text for r in rows])
                ranked = sorted(zip(scores, rows), key=lambda sr: -sr[0])
                kept = [
                    replace(r, rerank_score=float(s))
                    for s, r in ranked
                    if rerank_min_score is None or s >= rerank_min_score
                ]
                rows = kept[:top_m]
            else:
                rows = rows[:top_m]
        finally:
            conn.close()

        # Compression (Provence): prune each chunk to the sentences
        # that support the answer, using the trained keep/drop head. Off unless a
        # floor is set and a compressor is loaded. It never falls back to the
        # plain reranker, which scores query-echo and drops answers.
        if compress_min_score is not None and compressor is not None:
            rows = [replace(r, text=compressor.prune(query, r.text, compress_min_score, title=r.title)) for r in rows]

        # A plain length cap: keep each passage's N most relevant sentences. Works
        # on any text, prose included, since it ranks by relevance, not answer-support.
        if max_sentences is not None and reranker is not None:
            rows = [replace(r, text=cap_sentences(reranker, query, r.text, max_sentences)) for r in rows]

        text = fill_template(rows, template, pack_name=pack_name)
        emit(
            Tag.CONTEXT_BLOCK_BUILT,
            pack_name=pack_name,
            block_kind=BLOCK_KIND,
            chunk_count=len(rows),
        )
        result.blocks.append(text)
        result.packs.append(PackResult(pack_name, BLOCK_KIND, rows))
        trace[TraceKey.PACKS].append(
            {
                TraceKey.PACK_NAME: pack_name,
                TraceKey.DENSE: [{TraceKey.ID: c.id, TraceKey.RANK: c.rank, TraceKey.DISTANCE: c.score} for c in dense],
                TraceKey.KEYWORD: [{TraceKey.ID: c.id, TraceKey.RANK: c.rank, TraceKey.BM25: c.score} for c in keyword],
                TraceKey.FUSED: [{TraceKey.ID: c.id, TraceKey.SCORE: c.score} for c in fused],
                TraceKey.RETURNED: [r.id for r in rows],
            }
        )

    Path(trace_path).write_text(json.dumps(trace, indent=2) + "\n", encoding=ENCODING)

    if not built:
        reason = "no pack named" if not dirs else "no named pack is built (missing pack.db or pack.json)"
        emit(Tag.QUERY_UNANSWERED, reason=reason)
        return result

    emit(
        Tag.RETRIEVE_COMPLETE,
        block_count=len(result.blocks),
        trace_path=str(trace_path),
        elapsed_seconds=round(time.monotonic() - started, 4),
    )
    return result
