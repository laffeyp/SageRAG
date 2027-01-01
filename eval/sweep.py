"""Sweep the query-time retrieval knobs against the held-out set (sprint 024).

The reranker reorders only what dense+keyword retrieval already found, so if an
answer chunk never enters the fused candidate pool, no rerank can recover it.
This sweep widens the pool -- dense_k, keyword_k, rerank_k -- and records
recall@1/3/5 and MRR per configuration, with no rebuild. A rise with a wider
pool means first-stage recall was the limit; a flat line means the limit is the
embedder or the chunking, which costs a rebuild to change.

Reads every eval/questions-*.json, scores reranked only (the served path),
writes eval/sweep.json. Usage: `python eval/sweep.py`.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from check_questions import faults, report  # noqa: E402

from sagerag.inference.embedding import SentenceTransformerEmbedder  # noqa: E402
from sagerag.inference.reranking import default_reranker  # noqa: E402
from sagerag.packs.registry import pack_dir as find_pack  # noqa: E402
from sagerag.retrieval.evaluation import score  # noqa: E402
from sagerag.retrieval.search import SearchModels, SearchSettings  # noqa: E402

# (dense_k, keyword_k, rrf_k, rerank_k). First row is the current default.
CONFIGS = [
    (30, 30, 60, 30),
    (60, 60, 60, 60),
    (100, 100, 60, 100),
    (100, 100, 60, 30),
]

found = faults()
if found:
    report(found)
    raise SystemExit(1)

emb = SentenceTransformerEmbedder()
rr = default_reranker()

question_files = sorted(ROOT.glob("eval/questions-*.json"))
results = {}
for qf in question_files:
    q = json.loads(qf.read_text(encoding="utf-8"))
    pack_name = q["pack"]
    pack_dir = find_pack(ROOT / "packs", pack_name)
    rows = []
    for dk, kk, rk_rrf, rk in CONFIGS:
        settings = SearchSettings(top=10, dense_k=dk, keyword_k=kk, rrf_k=rk_rrf, rerank_k=rk)
        m = score(pack_dir, q["questions"], SearchModels(emb, rr), settings)
        row = {"dense_k": dk, "keyword_k": kk, "rrf_k": rk_rrf, "rerank_k": rk,
               "recall_at": m["recall_at"], "mrr": m["mrr"], "ndcg": m["ndcg"],
               "n": m["questions_in_corpus"]}
        rows.append(row)
        print(f"[{pack_name}] dk={dk} kk={kk} rerank_k={rk}: "
              f"R@1/3/5={m['recall_at']} mrr={m['mrr']} ndcg={m['ndcg']}")
    results[pack_name] = rows

out = {
    "embedder": "Qwen/Qwen3-Embedding-0.6B",
    "reranker": "BAAI/bge-reranker-v2-m3",
    "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    "configs": results,
}
(ROOT / "eval" / "sweep.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
print("\nwrote eval/sweep.json")
