"""evalharness.py -- score retrieval against a held-out question set (sprint 020).

A pack answers a question when it retrieves the answer passage -- which document
the passage comes from does not matter, because a pack composes across its
documents. So the metric is answer-passage retrieval: the rank of the first
retrieved chunk that contains the question's distinctive answer phrase, anywhere
in the pack. recall@k, MRR, and nDCG are computed on that rank. The floor is
calibrated from the rerank score of the answer passage (in-corpus) against the
top score of an out-of-corpus query. Labels are authored from the source text,
not read off the ranked output; this module only scores them.
"""
from __future__ import annotations

import math
from pathlib import Path

from stylerag.retrieval import retrieve
from stylerag.signals import new_emitter


def _phrase_rank(rows, phrase: str):
    """1-based rank of the first retrieved chunk containing the answer phrase, or None."""
    pl = phrase.lower()
    for i, r in enumerate(rows, 1):
        if pl in (r.get("text") or "").lower():
            return i
    return None


def _doc_rank(rows, answer_doc):
    """1-based rank of the first retrieved chunk from the answer document, or None.

    The looser, model-free view: did the served top-k reach the document that
    holds the answer, even if the chunk is not the one carrying the exact phrase.
    """
    if not answer_doc:
        return None
    import os
    want = os.path.basename(answer_doc)
    for i, r in enumerate(rows, 1):
        if os.path.basename(r.get("rel_path") or "") == want:
            return i
    return None


def _summary(xs):
    if not xs:
        return None
    xs = sorted(xs)
    return {"min": round(xs[0], 4), "median": round(xs[len(xs) // 2], 4),
            "max": round(xs[-1], 4), "n": len(xs)}


def _rows_for(pack_dir, query, embedder, reranker, dense_k, keyword_k, rrf_k, rerank_k, top_m):
    res = retrieve(
        [Path(pack_dir)], query, emit=new_emitter().emit, embedder=embedder, reranker=reranker,
        trace_path=Path(pack_dir).parent / "last_trace.json",
        dense_k=dense_k, keyword_k=keyword_k, rrf_k=rrf_k, rerank_k=rerank_k,
        rerank_min_score=None, top_m=top_m,  # floor off: see every score, score the full list
    )
    return res.packs[0].rows if res.packs else []


def score(pack_dir, questions, *, embedder, reranker=None,
          dense_k=30, keyword_k=30, rrf_k=60, rerank_k=30, top_m=10) -> dict:
    """Score `questions` (each {question, answer_phrase, in_corpus}) against the pack.

    Returns recall@1/3/5, MRR, and nDCG over the rank at which the answer passage
    is retrieved (any document), the per-question ranks, and the in-corpus vs
    out-of-corpus rerank-score separation for floor calibration.
    """
    in_corpus = [q for q in questions if q.get("in_corpus")]
    out_corpus = [q for q in questions if not q.get("in_corpus")]

    ranks, doc_ranks, in_scores = [], [], []
    for q in in_corpus:
        rows = _rows_for(pack_dir, q["question"], embedder, reranker, dense_k, keyword_k, rrf_k, rerank_k, top_m)
        rank = _phrase_rank(rows, q["answer_phrase"])
        ranks.append(rank)
        doc_ranks.append(_doc_rank(rows, q.get("answer_doc")))
        if rank is not None:  # the score of the actual answer passage
            s = rows[rank - 1].get("rerank_score")
            if s is not None:
                in_scores.append(float(s))

    out_scores = []
    for q in out_corpus:
        rows = _rows_for(pack_dir, q["question"], embedder, reranker, dense_k, keyword_k, rrf_k, rerank_k, top_m)
        tops = [r.get("rerank_score") for r in rows if r.get("rerank_score") is not None]
        if tops:
            out_scores.append(float(max(tops)))

    n = len(in_corpus)

    def recall_at(k):
        return round(sum(1 for r in ranks if r is not None and r <= k) / n, 3) if n else 0.0

    def doc_recall_at(k):
        return round(sum(1 for r in doc_ranks if r is not None and r <= k) / n, 3) if n else 0.0

    mrr = round(sum((1.0 / r) for r in ranks if r) / n, 3) if n else 0.0
    ndcg = round(sum((1.0 / math.log2(r + 1)) for r in ranks if r) / n, 3) if n else 0.0

    return {
        "questions_in_corpus": n,
        "recall_at": {"1": recall_at(1), "3": recall_at(3), "5": recall_at(5)},
        "document_recall_at": {"1": doc_recall_at(1), "3": doc_recall_at(3), "5": doc_recall_at(5)},
        "mrr": mrr,
        "ndcg": ndcg,
        "ranks": ranks,
        "doc_ranks": doc_ranks,
        "floor_separation": {"in_corpus": _summary(in_scores), "out_of_corpus": _summary(out_scores)},
    }
