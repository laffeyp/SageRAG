"""Shortening a passage to the sentences that matter to a query.

Two ways. `XProvenceCompressor` has a head trained to keep the sentences that support an answer
(Chirkova et al., Provence, ICLR 2025); it runs the model repository's own code and needs
spacy with `xx_sent_ud_sm`, the `compress` extra. `cap_sentences` keeps the k sentences the
reranker scores highest, and works on any text.

A threshold on the plain reranker's score is not used. It measures how a sentence echoes the
query and not whether it answers it, and it dropped answers at every threshold tried.
"""

from __future__ import annotations

import re
from typing import Protocol

from sagerag.inference.reranking import Reranker

XPROVENCE_ADAPTER = "xprovence"
PRUNED_CONTEXT = "pruned_context"
FIRST_SENTENCE = "first_sentence"

_SENT_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
DEFAULT_COMPRESSOR_MODEL = "naver/xprovence-reranker-bgem3-v2"


class Compressor(Protocol):
    """Prunes a passage to the part that answers the query; higher floor prunes more."""

    model: str
    adapter: str

    def prune(self, query: str, text: str, floor: float, title: str | None = None) -> str: ...


class XProvenceCompressor:
    """Provence's trained keep/drop head (Chirkova et al., NAVER, ICLR 2025).

    Unlike `prune_text` below -- which scores a sentence by how it echoes the
    query and so drops an answer the question does not repeat -- this head is
    fine-tuned to keep the sentences that support the answer. It is the fix for
    that defect. The model is `naver/xprovence-reranker-bgem3-v2`
    (the bge-reranker-v2-m3 backbone with the trained head), CC BY-NC-ND;
    loading it runs the model repo's own code (`trust_remote_code=True`) and
    needs spacy plus the `xx_sent_ud_sm` sentence model.
    """

    adapter = XPROVENCE_ADAPTER

    def __init__(self, model: str = DEFAULT_COMPRESSOR_MODEL) -> None:
        from transformers import AutoModel  # heavy; imported lazily like the reranker

        self.model = model
        self._m = AutoModel.from_pretrained(model, trust_remote_code=True)

    def prune(self, query: str, text: str, floor: float, title: str | None = None) -> str:
        # The title path tells the model what "it" is in a passage that does not say.
        # Without one the model takes the first sentence for a title, its own default.
        out = self._m.process(query, text, title=title or FIRST_SENTENCE, threshold=floor)
        pruned = out.get(PRUNED_CONTEXT) if isinstance(out, dict) else out
        return pruned if isinstance(pruned, str) and pruned.strip() else text


def default_compressor() -> Compressor:
    return XProvenceCompressor()


def split_sentences(text: str) -> list[str]:
    """Dependency-free sentence split: break after . ! or ? followed by whitespace."""
    return [s for s in _SENT_SPLIT_RE.split(text.strip()) if s.strip()]


def cap_sentences(reranker: Reranker, query: str, text: str, k: int) -> str:
    """Keep the `k` sentences of `text` most relevant to `query`, by the reranker,
    in their original order. This is a length cap, not an answer filter: it ranks
    sentences by relevance and keeps the top k, so it works on any text, prose
    included. A text of k or fewer sentences, or k <= 0, is returned unchanged.
    """
    if k <= 0:
        return text
    sentences = split_sentences(text)
    if len(sentences) <= k:
        return text
    scores = reranker(query, sentences)
    top = sorted(range(len(sentences)), key=lambda i: scores[i], reverse=True)[:k]
    return " ".join(sentences[i] for i in sorted(top))


def prune_text(reranker: Reranker, query: str, text: str, min_score: float, *, min_keep: int = 1) -> str:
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
