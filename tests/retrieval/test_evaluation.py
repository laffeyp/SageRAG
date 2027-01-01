"""test_evalharness.py (sprint 020): the metric arithmetic is correct, model-free.

A stub pack and a stub reranker fix the ranks, so recall@k, MRR, and nDCG are
checked against hand-worked values. The real measurement against the writing
pack is a gated run that writes eval/metrics.json.
"""
from pathlib import Path

import pytest

from sagerag.indexing.build import build_pack
from sagerag.inference.embedding import Embedder
from sagerag.retrieval.evaluation import score
from sagerag.retrieval.search import SearchModels
from sagerag.signals import new_emitter


class StubEmbedder(Embedder):
    model = "stub"
    adapter = "stub"

    def __call__(self, texts):
        return [[float(len(t) % 7), float(sum(map(ord, t)) % 11), 1.0] for t in texts]


class StubReranker:
    """Prefer alpha for the query 'q1', beta otherwise -> fixes the ranks."""

    def __call__(self, query, passages):
        prefer = "alpha" if query == "q1" else "beta"
        return [0.9 if prefer in p.lower() else 0.1 for p in passages]


def _build(tmp: Path) -> Path:
    src = tmp / "src"
    src.mkdir()
    (src / "alpha.md").write_text("# A\n\nalpha storage text here.\n", encoding="utf-8")
    (src / "beta.md").write_text("# B\n\nbeta indexing text here.\n", encoding="utf-8")
    pack_db = tmp / "packs" / "p" / "pack.db"
    build_pack(pack_name="p", source_dir=src, pack_path=pack_db,
               emit=new_emitter().emit, embedder=StubEmbedder(), workers=1)
    return pack_db


def test_metric_arithmetic_is_correct(tmp_path):
    pack_db = _build(tmp_path)
    questions = [
        {"question": "q1", "answer_doc": "alpha.md", "answer_phrase": "alpha", "in_corpus": True},
        {"question": "q2", "answer_doc": "alpha.md", "answer_phrase": "alpha", "in_corpus": True},
        {"question": "q3", "answer_doc": None, "answer_phrase": None, "in_corpus": False},
    ]
    m = score(pack_db.parent, questions, SearchModels(StubEmbedder(), StubReranker()))
    assert m["questions_in_corpus"] == 2
    assert m["ranks"] == [1, 2]                      # q1 -> alpha first; q2 -> alpha second
    assert m["recall_at"] == {"1": 0.5, "3": 1.0, "5": 1.0}
    # both answers are in alpha.md; q1 puts alpha first (doc_rank 1), q2 second (doc_rank 2)
    assert m["doc_ranks"] == [1, 2]
    assert m["document_recall_at"] == {"1": 0.5, "3": 1.0, "5": 1.0}
    assert m["mrr"] == 0.75                           # (1/1 + 1/2) / 2
    assert abs(m["ndcg"] - 0.815) < 0.002             # (1/log2 2 + 1/log2 3) / 2
    assert m["floor_separation"]["out_of_corpus"]["max"] == 0.9
    assert m["floor_separation"]["in_corpus"]["n"] == 2


@pytest.mark.through_real
def test_real_eval_on_writing_pack():
    import json

    from sagerag.inference.embedding import SentenceTransformerEmbedder
    from sagerag.inference.reranking import default_reranker
    from sagerag.packs.registry import pack_dir

    root = Path(__file__).resolve().parents[2]
    pack = pack_dir(root / "packs", "writing-focus")
    if not (pack / "pack.db").is_file():
        pytest.skip("writing-focus pack not built")
    q = json.loads((root / "eval" / "questions-writing-focus.json").read_text(encoding="utf-8"))
    emb = SentenceTransformerEmbedder()
    reranked = score(pack, q["questions"], SearchModels(emb, default_reranker()))
    baseline = score(pack, q["questions"], SearchModels(emb))
    assert 0.0 <= reranked["recall_at"]["5"] <= 1.0
    assert reranked["questions_in_corpus"] == sum(1 for x in q["questions"] if x["in_corpus"])
    # the reranker does real work: it moves the ranking, measured by MRR, which is
    # continuous and does not tie by chance the way a recall@k bucket can.
    assert reranked["mrr"] != baseline["mrr"]
