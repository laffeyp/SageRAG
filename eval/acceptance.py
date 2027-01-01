"""Acceptance pass (sprint 030): check every criterion in the plan's section B
and record eval/acceptance.json. Phase-3 close.

Checks, against the built packs in this environment:
  1. all five canonical packs built and durable (model, dim, counts in pack.json);
  2. the full CLI surface (add, remove, build, packs, fetch, inspect, serve);
  3. the README exists and states the measured recalls that match eval/metrics.json;
  4. document recall@5 >= 0.85 per measured pack (eval/metrics.json);
  5. the real-backend test suite is green (pytest -m through_real);
  6. per-query served latency is measured and within a stated budget (5 s warm).

Exit 0 when every check passes, non-zero otherwise, naming the failures.
Usage: `python eval/acceptance.py`.
"""
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sagerag.packs.registry import pack_dir  # noqa: E402

LATENCY_BUDGET_MS = 5000
CANONICAL = ["books", "git", "sw-arch", "writing", "writing-focus"]

checks = []


def record(criterion, ok, detail):
    checks.append({"criterion": criterion, "pass": bool(ok), "detail": detail})


# 1. packs built and durable
for pk in CANONICAL:
    d = pack_dir(ROOT / "packs", pk)
    meta = {}
    ok = (d / "pack.db").is_file() and (d / "pack.json").is_file()
    if ok:
        meta = json.loads((d / "pack.json").read_text(encoding="utf-8"))
        emb = meta.get("embedding", {})
        ok = bool(emb.get("model")) and bool(emb.get("dim")) and meta.get("chunk_count", 0) > 0
    record(f"pack_built:{pk}", ok,
           {"model": meta.get("embedding", {}).get("model"), "dim": meta.get("embedding", {}).get("dim"),
            "chunk_count": meta.get("chunk_count")})

# 2. CLI surface
help_text = subprocess.run([sys.executable, "-m", "sagerag", "--help"],
                           cwd=ROOT, capture_output=True, text=True).stdout
cmds = ["add", "remove", "build", "packs", "fetch", "inspect", "serve"]
record("cli_surface", all(c in help_text for c in cmds), {"found": [c for c in cmds if c in help_text]})

# 3 + 4. metrics: document recall@5 >= 0.85, and the README states the rounded recalls
metrics = json.loads((ROOT / "eval" / "metrics.json").read_text(encoding="utf-8"))
readme = (ROOT / "README.md").read_text(encoding="utf-8")
for pk, d in metrics["packs"].items():
    dr = d["reranked"]["document_recall_at"]["5"]
    record(f"doc_recall@5>=0.85:{pk}", dr >= 0.85, {"document_recall@5": dr})
    record(f"readme_states_recall:{pk}", f"{round(dr, 2):.2f}" in readme, {"rounded": f"{round(dr, 2):.2f}"})

readme_cmds = ["pip install", "sagerag add", "sagerag build", "sagerag remove", "sagerag serve"]
record("readme_install_to_serve", all(c in readme for c in readme_cmds),
       {"missing": [c for c in readme_cmds if c not in readme]})

# 5. real-backend suite green
rt = subprocess.run([sys.executable, "-m", "pytest", "-m", "through_real", "-q"],
                    cwd=ROOT, capture_output=True, text=True)
record("real_backend_tests_green", rt.returncode == 0, {"returncode": rt.returncode, "tail": rt.stdout.strip().splitlines()[-1:] if rt.stdout else []})

# 6. per-query served latency within budget
from sagerag.inference.embedding import SentenceTransformerEmbedder  # noqa: E402
from sagerag.inference.reranking import default_reranker  # noqa: E402
from sagerag.retrieval.search import SearchModels, SearchSettings, retrieve  # noqa: E402
from sagerag.signals import new_emitter  # noqa: E402

pack = pack_dir(ROOT / "packs", "sw-arch")
emb, rr = SentenceTransformerEmbedder(), default_reranker()


def _one(q):
    retrieve([pack], q, SearchSettings(top=5), SearchModels(emb, rr), emit=new_emitter().emit,
             trace_path=pack.parent / "last_trace.json")


_one("warm up")
qs = ["circuit breaker", "dependency inversion", "bounded context", "unit of work", "layered architecture"]
lat = []
for q in qs:
    t = time.monotonic()
    _one(q)
    lat.append((time.monotonic() - t) * 1000)
mean_ms = sum(lat) / len(lat)
record("latency_within_budget", mean_ms < LATENCY_BUDGET_MS,
       {"mean_ms": round(mean_ms), "budget_ms": LATENCY_BUDGET_MS})

overall = all(c["pass"] for c in checks)
result = {"passed": overall, "checks": checks}
(ROOT / "eval" / "acceptance.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")

for c in checks:
    print(("PASS" if c["pass"] else "FAIL"), c["criterion"], c["detail"])
print("\nACCEPTANCE:", "PASS" if overall else "FAIL")
sys.exit(0 if overall else 1)
