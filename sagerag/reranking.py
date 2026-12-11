"""reranking.py -- the Reranker interface and its adapters.

A reranker reads a query and a passage together and returns a relevance score.
It is the final stage of retrieval: RRF merges the dense and keyword orderings
but cannot judge relevance, so the answer often sits below rank 1. A
cross-encoder reorders the fused top-k by direct query-passage relevance.

`CrossEncoderReranker` runs in-process through `sentence-transformers`
(lazy-imported, so this module imports without it). The default model is
`BAAI/bge-reranker-v2-m3` (Apache-2.0); it runs on the GPU when torch finds one.

`retrieve` takes any `Reranker` behind this protocol, the same swappable-adapter
shape as the Embedder and Captioner. There is no Ollama adapter: Ollama exposes
no rerank endpoint (verified `/api/rerank` -> 404 on 0.40.19), only vectors and
text, so reranking runs in-process.
"""
from __future__ import annotations

from typing import Protocol

DEFAULT_RERANKER_MODEL = "BAAI/bge-reranker-v2-m3"


class Reranker(Protocol):
    """Scores each passage against the query; higher is more relevant."""

    model: str
    adapter: str

    def __call__(self, query: str, passages: list[str]) -> list[float]: ...


class CrossEncoderReranker:
    adapter = "sentence-transformers"

    def __init__(self, model: str = DEFAULT_RERANKER_MODEL):
        try:
            from sentence_transformers import CrossEncoder
        except ImportError as exc:
            raise ImportError(
                "CrossEncoderReranker needs the 'sentence-transformers' package "
                "(and torch). Install it with: pip install sentence-transformers"
            ) from exc
        self.model = model
        self._ce = CrossEncoder(model)

    def __call__(self, query: str, passages: list[str]) -> list[float]:
        if not passages:
            return []
        scores = self._ce.predict([(query, p) for p in passages])
        return [float(s) for s in scores]


def default_reranker() -> Reranker:
    return CrossEncoderReranker()
