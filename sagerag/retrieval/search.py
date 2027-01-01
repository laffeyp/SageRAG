"""Searching packs for the passages that match a query.

For each pack: embed the query, find candidates by vector and by keyword, fuse the two lists
by reciprocal rank, put the best first with the reranker, shorten them if asked, and set them
into the template. The last search is written to `last_trace.json`.
"""

from __future__ import annotations

import json
import time
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from pathlib import Path

from sagerag.document import ENCODING
from sagerag.inference.embedding import Embedder, embedder_for
from sagerag.inference.pruning import Compressor, cap_sentences
from sagerag.inference.reranking import Reranker
from sagerag.packs.registry import (
    DENSE_K,
    KEYWORD_K,
    PACK_DB,
    RRF_K,
    TOP,
    PackInfo,
    is_built,
)
from sagerag.packs.store import Candidate, FoundPassage, PackStore
from sagerag.retrieval.candidates import fts_query, fuse
from sagerag.retrieval.presentation import BLOCK_KIND, fill_template, load_template
from sagerag.signals import Emit, Tag

LAST_TRACE = "last_trace.json"
RERANK_K = 30  # candidates fetched for a reranker to choose from
REASON_LIMIT = 300  # characters of an error kept in a signal
NO_PACK_NAMED = "no pack named"
NONE_BUILT = "no named pack is built (missing pack.db or pack.json)"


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


@dataclass(frozen=True)
class SearchSettings:
    """How a search is made."""

    top: int = TOP  # passages returned from each pack
    sentences: int | None = None  # keep this many of each passage's best sentences; needs a reranker
    compress: float | None = None  # drop sentences the pruner scores below this; needs a pruner
    min_score: float | None = None  # leave out passages the reranker scores below this
    template: str | None = None  # template text; None is the default
    dense_k: int = DENSE_K
    keyword_k: int = KEYWORD_K
    rrf_k: int = RRF_K
    rerank_k: int = RERANK_K


@dataclass(frozen=True)
class SearchModels:
    """The models a search runs."""

    embedder: Embedder | None = None  # None: the one each pack was made with
    reranker: Reranker | None = None  # None: the passages stay in the fused order
    pruner: Compressor | None = None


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


@dataclass(frozen=True)
class _Found:
    """What one pack has for a query: its filled template, its passages, and the lists they came from."""

    block: str
    result: PackResult
    dense: list[Candidate]
    keyword: list[Candidate]
    fused: list[Candidate]  # those whose passages were fetched


def retrieve(
    pack_dirs: Sequence[Path],
    query: str,
    settings: SearchSettings,
    models: SearchModels,
    *,
    emit: Emit,
    trace_path: Path = Path(LAST_TRACE),
) -> RetrieveResult:
    """Search each built pack by the query and return one filled template per pack."""
    started = time.monotonic()
    emit(Tag.QUERY_RECEIVED, query_chars=len(query), packs=[_pack_name(d) for d in pack_dirs])
    built = [d for d in pack_dirs if is_built(d)]
    searched = (_search_pack(d, query, settings, models, emit) for d in built)
    found = [f for f in searched if f is not None]
    _write_trace(trace_path, query, found)
    result = RetrieveResult([f.block for f in found], [f.result for f in found], str(trace_path))
    if not built:
        emit(Tag.QUERY_UNANSWERED, reason=NONE_BUILT if pack_dirs else NO_PACK_NAMED)
        return result
    emit(
        Tag.RETRIEVE_COMPLETE,
        block_count=len(result.blocks),
        trace_path=str(trace_path),
        elapsed_seconds=round(time.monotonic() - started, 4),
    )
    return result


def _pack_name(pack_dir: Path) -> str:
    """The name `pack.json` gives the pack; the folder's name when there is none to read."""
    if not is_built(pack_dir):
        return pack_dir.name
    try:
        return PackInfo.read(pack_dir).name
    except (OSError, ValueError):
        return pack_dir.name


def _search_pack(
    pack_dir: Path, query: str, settings: SearchSettings, models: SearchModels, emit: Emit
) -> _Found | None:
    """What one pack has for the query; None when the query could not be embedded for it."""
    info = PackInfo.read(pack_dir)
    vector = _embed_query(info, query, models.embedder, emit)
    if vector is None:
        return None
    with PackStore.open(pack_dir / PACK_DB) as store:
        dense, keyword, ranked = _find_candidates(store, info.name, query, vector, settings, emit)
        # A reranker chooses the top from a wider pool; without one the fused order stands.
        fused = ranked[: settings.top if models.reranker is None else settings.rerank_k]
        rows = store.passages(fused)
    if models.reranker is not None:
        rows = _rerank(models.reranker, query, rows, settings.min_score)
    rows = _shorten(rows[: settings.top], query, settings, models)
    template = load_template() if settings.template is None else settings.template
    block = fill_template(rows, template, pack_name=info.name)
    emit(Tag.CONTEXT_BLOCK_BUILT, pack_name=info.name, block_kind=BLOCK_KIND, chunk_count=len(rows))
    return _Found(block, PackResult(info.name, BLOCK_KIND, rows), dense, keyword, fused)


def _embed_query(info: PackInfo, query: str, embedder: Embedder | None, emit: Emit) -> list[float] | None:
    """The query as a vector for this pack; None, with the reason signalled, when it cannot be had."""
    model = embedder.model if embedder is not None else info.embedding_model
    try:
        if embedder is None:
            embedder = embedder_for(info.embedding_adapter, info.embedding_model)
            model = embedder.model
        vector = embedder.embed_query(query)
        if info.embedding_dim is not None and len(vector) != info.embedding_dim:
            raise ValueError(f"query dim {len(vector)} != pack dim {info.embedding_dim}")
    except Exception as exc:  # noqa: BLE001 - the embedder is injected or remote; any failure skips this pack
        reason = f"{type(exc).__name__}: {exc}"[:REASON_LIMIT]
        emit(Tag.QUERY_EMBED_FAILED, pack_name=info.name, reason=reason, model=str(model))
        return None
    emit(Tag.QUERY_EMBEDDED, dim=len(vector), model=model)
    return vector


def _find_candidates(
    store: PackStore, pack_name: str, query: str, vector: list[float], settings: SearchSettings, emit: Emit
) -> tuple[list[Candidate], list[Candidate], list[Candidate]]:
    """The nearest by vector, the matches by keyword, and the two fused."""
    dense = store.nearest(vector, settings.dense_k)
    emit(Tag.DENSE_RANKED, pack_name=pack_name, candidate_count=len(dense))
    keyword = store.matching(fts_query(query), settings.keyword_k)
    emit(Tag.KEYWORD_RANKED, pack_name=pack_name, candidate_count=len(keyword))
    fused = fuse(dense, keyword, settings.rrf_k)
    emit(Tag.RESULTS_FUSED, pack_name=pack_name, fused_count=len(fused), top_m=settings.top)
    return dense, keyword, fused


def _rerank(reranker: Reranker, query: str, rows: list[FoundPassage], min_score: float | None) -> list[FoundPassage]:
    """The passages best first by the reranker, without those it scores below `min_score`."""
    if not rows:
        return rows
    # The reranker reads what was indexed: the title path, then the passage.
    scores = reranker(query, [f"{r.title}\n{r.text}" if r.title else r.text for r in rows])
    ranked = sorted(zip(scores, rows), key=lambda scored: -scored[0])
    return [replace(r, rerank_score=float(s)) for s, r in ranked if min_score is None or s >= min_score]


def _shorten(
    rows: list[FoundPassage], query: str, settings: SearchSettings, models: SearchModels
) -> list[FoundPassage]:
    """The passages pruned and capped, as far as the settings ask and the models allow."""
    # The pruner keeps the sentences that support an answer. The reranker does not stand in
    # for it: it scores how a sentence echoes the query, and drops answers.
    if settings.compress is not None and models.pruner is not None:
        rows = [
            replace(r, text=models.pruner.prune(query, r.text, settings.compress, title=r.title)) for r in rows
        ]
    # A length cap: each passage's most relevant sentences, which works on any text, prose included.
    if settings.sentences is not None and models.reranker is not None:
        rows = [replace(r, text=cap_sentences(models.reranker, query, r.text, settings.sentences)) for r in rows]
    return rows


def _write_trace(trace_path: Path, query: str, found: list[_Found]) -> None:
    """Write what each pack's search saw and returned."""
    trace = {TraceKey.QUERY: query, TraceKey.PACKS: [_trace_entry(f) for f in found]}
    trace_path.write_text(json.dumps(trace, indent=2) + "\n", encoding=ENCODING)


def _trace_entry(found: _Found) -> dict[str, object]:
    return {
        TraceKey.PACK_NAME: found.result.pack_name,
        TraceKey.DENSE: [{TraceKey.ID: c.id, TraceKey.RANK: c.rank, TraceKey.DISTANCE: c.score} for c in found.dense],
        TraceKey.KEYWORD: [{TraceKey.ID: c.id, TraceKey.RANK: c.rank, TraceKey.BM25: c.score} for c in found.keyword],
        TraceKey.FUSED: [{TraceKey.ID: c.id, TraceKey.SCORE: c.score} for c in found.fused],
        TraceKey.RETURNED: [r.id for r in found.result.rows],
    }
