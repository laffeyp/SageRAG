"""Rerankers: they score passages against a query, so the best can be put first."""

from __future__ import annotations

from typing import Protocol

from sagerag.inference.embedding import Adapter

DEFAULT_RERANKER_MODEL = "BAAI/bge-reranker-v2-m3"


class Reranker(Protocol):
    """Scores each passage against the query; higher is more relevant."""

    model: str
    adapter: str

    def __call__(self, query: str, passages: list[str]) -> list[float]: ...


class CrossEncoderReranker:
    adapter: str = Adapter.SENTENCE_TRANSFORMERS

    def __init__(self, model: str = DEFAULT_RERANKER_MODEL) -> None:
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
