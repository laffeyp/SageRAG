"""Depth probe: where does the answer chunk sit in first-stage retrieval?

The pool sweep (sprint 024) showed recall@5 flat as the candidate pool grew,
so reranking is not the issue. Two causes remain and need opposite fixes:
the answer chunk is retrieved but ranked low (a ranking problem), or it is not
retrieved at all (an embedder/chunking/keyword problem). This probe retrieves a
deep pool (200) with NO reranker and records the fused rank at which each
question's answer phrase first appears. It then buckets the ranks: within 10,
within 50, within 200, or never found in 200. Never-found means first-stage
retrieval misses the chunk; found-but-deep means ranking is the lever.

Reads every eval/questions-*.json, writes eval/depth.json.
Usage: `python eval/depth.py`.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from check_questions import faults, report  # noqa: E402

from sagerag.inference.embedding import SentenceTransformerEmbedder  # noqa: E402
from sagerag.packs.registry import pack_dir as find_pack  # noqa: E402
from sagerag.retrieval.evaluation import score  # noqa: E402
from sagerag.retrieval.search import SearchModels, SearchSettings  # noqa: E402

DEPTH = 200

found = faults()
if found:
    report(found)
    raise SystemExit(1)

emb = SentenceTransformerEmbedder()

out = {"depth": DEPTH, "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "packs": {}}
for qf in sorted(ROOT.glob("eval/questions-*.json")):
    q = json.loads(qf.read_text(encoding="utf-8"))
    pack_dir = find_pack(ROOT / "packs", q["pack"])
    # No reranker -> rows are the fused dense+keyword order; top=DEPTH keeps 200.
    settings = SearchSettings(top=DEPTH, dense_k=DEPTH, keyword_k=DEPTH, rrf_k=60)
    m = score(pack_dir, q["questions"], SearchModels(emb), settings)
    ranks = m["ranks"]
    n = len(ranks)
    within = lambda k: sum(1 for r in ranks if r is not None and r <= k)
    never = sum(1 for r in ranks if r is None)
    out["packs"][q["pack"]] = {
        "n": n,
        "within_10": within(10), "within_50": within(50), "within_200": within(200),
        "never_in_200": never,
        "ranks": ranks,
    }
    print(f"[{q['pack']}] n={n}  within10={within(10)}  within50={within(50)}  "
          f"within200={within(200)}  never={never}")

(ROOT / "eval" / "depth.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
print("wrote eval/depth.json")
