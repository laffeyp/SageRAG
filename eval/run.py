"""Run the held-out eval against the built packs and record eval/metrics.json.

Repeatable measurement: scores every eval/questions-*.json against the pack it
names, with the real Qwen3 embedder and the bge reranker, then again with no
reranker as a baseline, derives a per-pack refusal floor from the in-corpus vs
out-of-corpus separation, and writes eval/metrics.json keyed by pack. The
embedder and reranker load once and are reused across packs. Usage:
`python eval/run.py`.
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
from sagerag.retrieval.search import SearchModels  # noqa: E402

EMBEDDER = "Qwen/Qwen3-Embedding-0.6B"
RERANKER = "BAAI/bge-reranker-v2-m3"

found = faults()
if found:
    report(found)
    raise SystemExit(1)

question_files = sorted(ROOT.glob("eval/questions-*.json"))
emb = SentenceTransformerEmbedder()
rr = default_reranker()

packs = {}
for qf in question_files:
    q = json.loads(qf.read_text(encoding="utf-8"))
    pack_name = q["pack"]
    pack_dir = find_pack(ROOT / "packs", pack_name)
    reranked = score(pack_dir, q["questions"], SearchModels(emb, rr))
    baseline = score(pack_dir, q["questions"], SearchModels(emb))

    sep = reranked["floor_separation"]
    out_max = sep["out_of_corpus"]["max"] if sep["out_of_corpus"] else None
    in_min = sep["in_corpus"]["min"] if sep["in_corpus"] else None
    separated = out_max is not None and in_min is not None and in_min > out_max
    recommended = round((out_max + in_min) / 2, 3) if separated else None

    packs[pack_name] = {
        "questions_file": qf.name,
        "questions": len(q["questions"]),
        "reranked": reranked,
        "no_reranker_baseline": baseline,
        "floor": {
            "out_of_corpus_max": out_max,
            "in_corpus_min": in_min,
            "separated": separated,
            "recommended": recommended,
            "note": "per-pack midpoint of the gap when in-corpus clears out-of-corpus; None means the"
                    " separation did not hold, so no score floor is recommended for this pack",
        },
    }
    print(f"\n[{pack_name}]  n={reranked['questions_in_corpus']}")
    print("  phrase recall@1/3/5 reranked", reranked["recall_at"], " baseline", baseline["recall_at"])
    print("  document recall@1/3/5 reranked", reranked["document_recall_at"], " baseline", baseline["document_recall_at"])
    print("  mrr", reranked["mrr"], "ndcg", reranked["ndcg"],
          " (baseline mrr", baseline["mrr"], "ndcg", baseline["ndcg"], ")")
    print("  floor in_min", in_min, "out_max", out_max, "separated", separated, "recommended", recommended)

metrics = {
    "embedder": EMBEDDER,
    "reranker": RERANKER,
    "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    "packs": packs,
}
(ROOT / "eval" / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
print("\nwrote eval/metrics.json for packs:", ", ".join(packs))
