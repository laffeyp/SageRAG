"""Run the held-out eval against a built pack and record eval/metrics.json.

Repeatable measurement: reads eval/questions.json, scores the pack named there
with the real Qwen3 embedder and the bge reranker, scores it again with no
reranker as a baseline, derives a floor from the in-corpus vs out-of-corpus
separation, and writes eval/metrics.json. Usage: `python eval/run.py`.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from stylerag.evalharness import score  # noqa: E402
from stylerag.embedding import SentenceTransformerEmbedder  # noqa: E402
from stylerag.reranking import default_reranker  # noqa: E402

q = json.loads((ROOT / "eval" / "questions.json").read_text(encoding="utf-8"))
pack = ROOT / "packs" / f"{q['pack']}.knowledge"
emb = SentenceTransformerEmbedder()
rr = default_reranker()

reranked = score(pack, q["questions"], embedder=emb, reranker=rr)
baseline = score(pack, q["questions"], embedder=emb, reranker=None)

sep = reranked["floor_separation"]
out_max = sep["out_of_corpus"]["max"] if sep["out_of_corpus"] else None
in_min = sep["in_corpus"]["min"] if sep["in_corpus"] else None
separated = out_max is not None and in_min is not None and in_min > out_max
recommended = round((out_max + in_min) / 2, 3) if separated else 0.1

metrics = {
    "pack": q["pack"],
    "embedder": "Qwen/Qwen3-Embedding-0.6B",
    "reranker": "BAAI/bge-reranker-v2-m3",
    "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    "questions": len(q["questions"]),
    "reranked": reranked,
    "no_reranker_baseline": baseline,
    "floor": {
        "out_of_corpus_max": out_max,
        "in_corpus_min": in_min,
        "separated": separated,
        "recommended": recommended,
        "note": "midpoint of the gap when in-corpus clears out-of-corpus; else keep 0.1 and grow the set",
    },
}
(ROOT / "eval" / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
print("recall@1  reranked", reranked["recall_at"]["1"], " baseline", baseline["recall_at"]["1"])
print("recall@3  reranked", reranked["recall_at"]["3"], " recall@5", reranked["recall_at"]["5"])
print("mrr", reranked["mrr"], " ndcg", reranked["ndcg"])
print("ranks", reranked["ranks"])
print("floor: in_corpus_min", in_min, " out_of_corpus_max", out_max, " separated", separated, " recommended", recommended)
