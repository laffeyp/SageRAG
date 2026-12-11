"""compression.py -- knowledge-side context compression (Provence's method).

A retrieved knowledge chunk is 400-700 tokens, most of it not about the query.
Compression prunes each chunk to the sentences that bear on the query before it
reaches the model: split the chunk into sentences, score each against the query
with the reranker already loaded for retrieval (BAAI/bge-reranker-v2-m3), and
keep the ones scoring at or above a threshold. The top-scoring sentence is
always kept, so a chunk never prunes to nothing.

This is the method of Provence (Chirkova et al., NAVER, ICLR 2025): prune with
the reranker, in one scoring pass. Provence trains a joint keep/drop head into
the reranker for sharper calibration; its weights (naver/xprovence-reranker-
bgem3-v2, CC BY-NC-ND) are a possible upgrade, not a dependency. This runs the
plain, Apache-2.0 bge-reranker-v2-m3 StyleRAG already ships -- no new model, no
new dependency, no remote code to execute.

The threshold is a raw reranker score, not a probability, and raw scores are not
comparable across packs (the same reason the rerank refusal floor ships off by
default). So compression ships off (min_score=None), and a deployment sets a
floor it has measured on its own packs.
"""
from __future__ import annotations

import re

_SENT_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


def split_sentences(text: str) -> list[str]:
    """Dependency-free sentence split: break after . ! or ? followed by whitespace."""
    return [s for s in _SENT_SPLIT_RE.split(text.strip()) if s.strip()]


def prune_text(reranker, query: str, text: str, min_score: float, *, min_keep: int = 1) -> str:
    """Prune `text` to the sentences scoring >= min_score against `query`.

    Scores every sentence with `reranker(query, sentences)`, keeps those at or
    above `min_score`, and always keeps the top `min_keep` by score so the
    result is never empty. Kept sentences stay in their original order. A text of
    one sentence or fewer is returned unchanged.
    """
    sentences = split_sentences(text)
    if len(sentences) <= 1:
        return text
    scores = reranker(query, sentences)
    by_score = sorted(range(len(sentences)), key=lambda i: scores[i], reverse=True)
    keep = {i for i in range(len(sentences)) if scores[i] >= min_score}
    keep.update(by_score[:min_keep])
    return " ".join(sentences[i] for i in sorted(keep))
