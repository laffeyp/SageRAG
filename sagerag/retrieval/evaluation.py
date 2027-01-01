"""Scoring retrieval against questions whose answers are known.

A question counts as answered by the first passage that contains its answer phrase, whichever
document it comes from. Recall, MRR and nDCG are worked out from that rank.
"""

from __future__ import annotations

import math
import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from sagerag.packs.store import FoundPassage
from sagerag.retrieval.search import LAST_TRACE, SearchModels, SearchSettings, retrieve
from sagerag.signals import new_emitter

LOWEST = "min"
MEDIAN = "median"
HIGHEST = "max"
COUNT = "n"
QUESTIONS_IN_CORPUS = "questions_in_corpus"
RECALL_AT = "recall_at"
DOCUMENT_RECALL_AT = "document_recall_at"
MRR = "mrr"
NDCG = "ndcg"
RANKS = "ranks"
DOC_RANKS = "doc_ranks"
FLOOR_SEPARATION = "floor_separation"
AT_1 = "1"
AT_3 = "3"
AT_5 = "5"
IN_CORPUS = "in_corpus"
OUT_OF_CORPUS = "out_of_corpus"
QUESTION = "question"
ANSWER_PHRASE = "answer_phrase"
ANSWER_DOC = "answer_doc"

SCORING = SearchSettings(top=10)  # no floor, so every score is seen and the whole list is scored


def _phrase_rank(rows: list[FoundPassage], phrase: str) -> int | None:
    """1-based rank of the first retrieved chunk containing the answer phrase, or None."""
    pl = phrase.lower()
    for i, r in enumerate(rows, 1):
        if pl in r.text.lower():
            return i
    return None


def _doc_rank(rows: list[FoundPassage], answer_doc: str | None) -> int | None:
    """1-based rank of the first retrieved chunk from the answer document, or None.

    The looser, model-free view: did the served top-k reach the document that
    holds the answer, even if the chunk is not the one carrying the exact phrase.
    """
    if not answer_doc:
        return None
    want = os.path.basename(answer_doc)
    for i, r in enumerate(rows, 1):
        if os.path.basename(r.rel_path) == want:
            return i
    return None


def _summary(xs: list[float]) -> dict[str, float] | None:
    if not xs:
        return None
    xs = sorted(xs)
    return {LOWEST: round(xs[0], 4), MEDIAN: round(xs[len(xs) // 2], 4), HIGHEST: round(xs[-1], 4), COUNT: len(xs)}


def _rows_for(pack_dir: Path, query: str, models: SearchModels, settings: SearchSettings) -> list[FoundPassage]:
    res = retrieve(
        [pack_dir], query, settings, models, emit=new_emitter().emit, trace_path=pack_dir.parent / LAST_TRACE
    )
    return res.packs[0].rows if res.packs else []


def _rank_answers(
    pack_dir: Path, questions: Sequence[Mapping[str, Any]], models: SearchModels, settings: SearchSettings
) -> tuple[list[int | None], list[int | None], list[float]]:
    """For questions the pack can answer: the rank of the answer phrase, the rank of the answer
    document, and the rerank score of each answer passage that was found and scored."""
    ranks: list[int | None] = []
    doc_ranks: list[int | None] = []
    scores: list[float] = []
    for q in questions:
        rows = _rows_for(pack_dir, q[QUESTION], models, settings)
        rank = _phrase_rank(rows, q[ANSWER_PHRASE])
        ranks.append(rank)
        doc_ranks.append(_doc_rank(rows, q.get(ANSWER_DOC)))
        if rank is not None:  # the score of the actual answer passage
            s = rows[rank - 1].rerank_score
            if s is not None:
                scores.append(float(s))
    return ranks, doc_ranks, scores


def _best_scores(
    pack_dir: Path, questions: Sequence[Mapping[str, Any]], models: SearchModels, settings: SearchSettings
) -> list[float]:
    """For questions the pack cannot answer: the best rerank score each one drew."""
    scores: list[float] = []
    for q in questions:
        rows = _rows_for(pack_dir, q[QUESTION], models, settings)
        tops = [r.rerank_score for r in rows if r.rerank_score is not None]
        if tops:
            scores.append(float(max(tops)))
    return scores


def _recall_at(ranks: list[int | None], k: int) -> float:
    """The share of the questions answered within the first `k` passages."""
    return round(sum(1 for r in ranks if r is not None and r <= k) / len(ranks), 3) if ranks else 0.0


def score(
    pack_dir: Path,
    questions: Sequence[Mapping[str, Any]],
    models: SearchModels,
    settings: SearchSettings = SCORING,
) -> dict[str, Any]:
    """Score `questions` (each {question, answer_phrase, in_corpus}) against the pack.

    Returns recall@1/3/5, MRR, and nDCG over the rank at which the answer passage
    is retrieved (any document), the per-question ranks, and the in-corpus vs
    out-of-corpus rerank-score separation for floor calibration.
    """
    in_corpus = [q for q in questions if q.get(IN_CORPUS)]
    out_corpus = [q for q in questions if not q.get(IN_CORPUS)]
    ranks, doc_ranks, in_scores = _rank_answers(pack_dir, in_corpus, models, settings)
    out_scores = _best_scores(pack_dir, out_corpus, models, settings)
    n = len(in_corpus)
    mrr = round(sum((1.0 / r) for r in ranks if r) / n, 3) if n else 0.0
    ndcg = round(sum((1.0 / math.log2(r + 1)) for r in ranks if r) / n, 3) if n else 0.0
    return {
        QUESTIONS_IN_CORPUS: n,
        RECALL_AT: {AT_1: _recall_at(ranks, 1), AT_3: _recall_at(ranks, 3), AT_5: _recall_at(ranks, 5)},
        DOCUMENT_RECALL_AT: {
            AT_1: _recall_at(doc_ranks, 1),
            AT_3: _recall_at(doc_ranks, 3),
            AT_5: _recall_at(doc_ranks, 5),
        },
        MRR: mrr,
        NDCG: ndcg,
        RANKS: ranks,
        DOC_RANKS: doc_ranks,
        FLOOR_SEPARATION: {IN_CORPUS: _summary(in_scores), OUT_OF_CORPUS: _summary(out_scores)},
    }
