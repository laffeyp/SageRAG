# Sprint 024 — candidate-pool sweep (diagnose where recall is lost)

---

```yaml
---
id: 024
status: closed
phase: 3
pass_kind: functional
---
```

---

## scope

Decide, by measurement on the held-out set, whether `sw-arch`'s low served recall comes from a too-small candidate pool, from first-stage retrieval missing the answer chunk, or from ranking. The reranker only reorders what dense and keyword retrieval already found, so the question is testable: widen the pool and see whether recall moves.

One concept: find which stage caps recall, so stage 3 spends its effort on the real lever and not the wrong one. No change to build, retrieve, or serve — this measures them.

Done when the sweep and a depth probe are recorded and the capping stage is named.

---

## prerequisites

- 021 (packs built), 022 (held-out set, 201 pairs).

## context_files

- `stylerag-productionization-plan.md` stage 3.
- `stylerag/evalharness.py` — `score()` takes `dense_k`, `keyword_k`, `rrf_k`, `rerank_k`, `top_m`; returns `recall_at`, `ranks`.

---

## signal contract

### Emits

- None new. The sweep drives `retrieve` (existing v0.5 tags). No vocabulary change.

---

## artifact contract

### Files created

- `eval/sweep.py` — scores both packs over a grid of pool widths; writes `eval/sweep.json`.
- `eval/depth.py` — retrieves a deep pool (200) with no reranker and records the fused rank at which each answer phrase first appears; writes `eval/depth.json`.

### Content assertions

- `eval/sweep.json` holds recall@1/3/5 and MRR per pack per configuration.
- `eval/depth.json` holds, per pack, the counts of answer chunks within 10, 50, 200, and never-in-200.

---

## observation contract

### Real (the measurement)

- Score `sw-arch` and `writing-focus` at pool widths (dense_k, keyword_k, rerank_k) of 30, 60, and 100; read whether recall@5 rises with width.
- Probe the fused depth: for how many questions is the answer chunk within the top 200 at all.

---

## done criteria

The capping stage is named from the recorded numbers.

---

## outcome (closed 2026-12-10)

Negative, and decisive. `sw-arch` recall@5 held at 0.409 across pool widths 30, 60, and 100; `writing-focus` dipped from 0.68 to 0.64 at width 100. The depth probe found the answer chunk within the fused top 200 for 151 of 176 `sw-arch` questions (86%), within 50 for 121, within 10 for 83; 25 (14%) were never in 200. All 25 `writing-focus` answers were within 200.

Conclusion: pool size is not the lever — widening it changes recall@5 by zero on `sw-arch`. The answer chunk is usually retrieved (86%) but ranked below the served cut, so the ceiling is ranking and the metric's strictness, confounded: a "miss" can mean the reranker ranked the exact phrase chunk low, or it ranked a different chunk that answers the question just as well, and exact-phrase match cannot tell these apart. This routed stage 3 to the judged eval (025) and content profiles (026), not to a pool or tokenizer change. `dense_k` stays 30 (as good as 100, cheaper).

## notes

- The sweep and probe confirmed a known RAG mechanism (first-stage recall caps the pipeline; a reranker cannot surface what was not retrieved). The measurement that was genuinely needed was this corpus's own numbers, which are not lookup-able; the mechanism was not.

---

## self-review checklist

- [x] Scope is one concept: name the capping stage from measurement.
- [x] Signal contract: no new tag.
- [x] Artifact contract gradable: the two scripts and their JSON outputs.
- [x] Observation contract present: the pool sweep and the depth probe.
- [x] Outcome recorded with the numbers and the routing decision.
