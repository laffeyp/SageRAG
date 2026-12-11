# Sprint 027 — larger embedder, only if still short

---

```yaml
---
id: 027
status: skipped
phase: 3
pass_kind: functional
---
```

---

## scope

Conditional. If document recall@5 against the labels (025) stays under the 0.85 target after the right content profile (026), raise the embedder from Qwen3-Embedding-0.6B to Qwen3-Embedding-4B, the documented quality jump, and weigh the gain against its cost. The 0.6B was chosen for speed; the paper reports the 4B/8B "achieve the best performance," the 8B ranked first on MMTEB at 70.58 ([Qwen3-Embedding paper, arXiv 2506.05176](https://arxiv.org/html/2506.05176v3)).

A pack's vectors are model-specific, so a new embedder means a fresh build and a new pack; the two cannot share a `pack.db`. Build one pack (the one with the worst recall) under 4B, score it against the labels, and compare the recall gain to the added build time and per-query latency.

One concept: does a stronger embedder clear the recall target, and at what cost. No change to the interfaces — `SentenceTransformerEmbedder` already takes a model name.

Done when the 4B recall and its build-time and query-latency cost are recorded, and a choice is made: adopt 4B as the default, keep 0.6B, or offer both as a deployment parameter.

---

## entry condition

- Run only if 026's document recall@5 is under 0.85 on a representative pack. If 026 clears the target, this sprint does not run; record that it was skipped and why.

> **Skipped 2026-12-10.** The entry condition is not met. After sprint 026, document recall@5 is 0.98 (`sw-arch`) and 0.96 (`writing-focus`) — first-stage retrieval with the 0.6B embedder already reaches the answer document almost every time, so a larger embedder has nothing to recover. The 4B model is not built. Revisit only if a new pack's document recall@5 falls under 0.85.

## prerequisites

- 025 (document recall against the labels), 026 (profiles). Hardware holds the 4B model (roughly 8 GB; the 0.6B runs on MPS here, the 4B needs checking).

## context_files

- `stylerag-productionization-plan.md` stage 3, sprint 027.
- `stylerag/embedding.py` — `SentenceTransformerEmbedder(model=...)`; `DEFAULT_MODEL`.
- `eval/metrics.json` — 026's document recall, the trigger.

## signal contract

### Emits

- None new. A build with a different model fires the existing build trace; `pack.json` already records the model and dim. No vocabulary change.

## artifact contract

### Files created / modified

- A 4B-built pack under `packs/` (git-ignored); `eval/metrics.json` gains its document recall and phrase recall, build wall-clock, and mean per-query latency.
- If 4B is adopted as default: one line in `stylerag/embedding.py` (`DEFAULT_MODEL`) and a recorded Decision; otherwise no code change.

### Content assertions

- The 4B pack's `pack.json` records `Qwen/Qwen3-Embedding-4B` and its dim.
- `eval/metrics.json` carries the 4B document recall beside the 0.6B recall for the same pack and questions, plus build time and per-query latency for each.

### Command exit codes

- `.venv/bin/python eval/run.py` returns 0 on the 4B pack.

## observation contract

### Real (gated; the measurement)

- Build one pack with 4B, score it with `eval/run.py` over the same held-out questions as the 0.6B pack, and record the document-recall delta, the build wall-clock, and the mean per-query served latency (the 4B query embed is slower). State the adopt/keep/parameterize decision from these numbers.

## done criteria

The 4B document recall and its cost recorded against the 0.6B baseline; a stated, grounded choice of default embedder. If the entry condition did not hold, a recorded skip.

## notes

- Vectors from two models never mix in one pack (sprint-018 in-place-vs-fresh rule): a model change forces a fresh build.
- If 4B does not fit the hardware or its latency breaks the per-query budget, record that and keep 0.6B; the honest outcome is the measured limit, not a forced adoption.

## self-review checklist

- [x] Scope is one concept, and conditional on 026's document recall.
- [x] `context_files` covers the embedder seam and the trigger metric.
- [x] Signal contract: no new tag; `pack.json` records the model.
- [x] Artifact contract gradable: the 4B pack, the recorded recall and cost, one exit code.
- [x] Observation contract present: a real 4B build scored against the 0.6B baseline with cost.
- [x] Entry condition stated so the sprint is skipped cleanly when 026 already clears the target.
