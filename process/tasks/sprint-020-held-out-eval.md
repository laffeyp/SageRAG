# Sprint 020 — held-out eval set and the retrieval-metric harness

---

```yaml
---
id: 020
status: closed
phase: 3
pass_kind: functional
---
```

---

## scope

Measure retrieval honestly. Author a held-out question set whose answers are fixed from the source documents — by reading and grepping the corpus, before any retrieval runs — not read off the ranked output (the defect that made the earlier `eval.py` circular). Build a metric harness that runs the real served path (real Qwen3 embeddings, the cross-encoder reranker, the refusal floor) against a real pack and scores recall@k, MRR, and nDCG at document grain, plus the stricter answer-phrase presence. Calibrate the `rerank_min_score` floor by the separation between in-corpus questions and out-of-corpus ones, and record the numbers to a committed `eval/metrics.json`. Retire the circular scratch `eval.py`.

One concept: a defensible measurement of retrieval. The pack is the three-book writing pack (`corpora/writing-focus`, text, fast to build); the harness is pack-agnostic, so the ten-book pack is measured later with the same tool. No change to build, retrieve, or serve — this sprint measures them.

Done when `eval/questions.json` holds the labeled set (each question → the document that answers it and a distinctive phrase from that document's source text, grep-confirmed), the harness scores the real pack and writes `eval/metrics.json` with recall@1/3/5, MRR, nDCG, and the in-corpus vs out-of-corpus rerank-score separation, and removing the reranker measurably changes the numbers.

---

## prerequisites

- 015–019. The reranker is wired (017); `corpora/writing-focus` is fetchable (016); the real Qwen3 embedder and bge reranker load.

## context_files

- `sdd-kit-3/AGENTS.md`.
- `stylerag-productionization-design.md` §1.7 (labels written from the questions and corpus before any retrieval, by someone who has not seen the output; recall@k/MRR/nDCG measure relevance, so an answer-phrase check adds utility; the earlier six-question set is discarded) and §4 (the 0.1 floor is unvalidated — calibrate here).
- `stylerag/retrieval.py` — `retrieve(..., reranker, rerank_k, rerank_min_score, top_m)` and the row fields (`rel_path`, `text`, `rerank_score`).
- `stylerag/reranking.py` — `default_reranker`; `stylerag/embedding.py` — `SentenceTransformerEmbedder` (Qwen3).
- `corpora/writing-focus/` — Strunk *The Elements of Style*, Fowler *The King's English*, Quiller-Couch *On the Art of Writing* (the documents the questions are grounded in).
- `BLACKBOARD.md` — the 2026-12-08 "Metric built" entry (the circular `eval.py` this retires) and the 2026-12-09 resequence.

---

## signal contract

### Emits

- None new. The harness drives `retrieve`, which emits its existing tags; the harness scores their result. No vocabulary change (34 tags, v0.5).

### Invariants

- The question labels are fixed before any retrieval is run against the pack, and committed; they are not adjusted to improve a score.
- No `signals/*.json` change.

---

## artifact contract

### Files created

- `eval/questions.json` — the held-out set: a list of `{question, answer_doc, answer_phrase, in_corpus}` items, the phrases grep-confirmed present in the named document's source text; plus out-of-corpus questions (`in_corpus: false`) for the refusal calibration.
- `stylerag/evalharness.py` — `score(pack_dir, questions, embedder, reranker, ...) -> dict`: runs retrieve per question, computes document-level recall@1/3/5, MRR, nDCG, answer-phrase-presence@k, and the rerank-score distribution for in-corpus vs out-of-corpus questions.
- `eval/metrics.json` — the recorded run: the metrics above, the pack, the models, and the chosen floor.
- `tests/test_evalharness.py`.

### Content assertions

- `eval/questions.json` parses; every `in_corpus` item's `answer_phrase` occurs in `corpora/writing-focus/<answer_doc>` (grep-confirmed); there is at least one `in_corpus: false` item.
- `stylerag/evalharness.py` defines `score(...)` returning a dict with `recall_at` (1/3/5), `mrr`, `ndcg`, and `floor_separation` (in-corpus vs out-of-corpus rerank-score summaries).
- `eval/metrics.json` exists with those keys and names the pack and the embedder/reranker models.

### Command exit codes

- `.venv/bin/python -m pytest tests/test_evalharness.py -q` returns 0.
- `.venv/bin/python -m pytest -k "not kleppmann and not real_ollama and not through_real"` returns 0.

---

## observation contract

### Deterministic (always runs; `StubEmbedder` + stub reranker, no network)

- `score()` on a tiny stub pack with known labels computes recall@1, MRR, and nDCG correctly against a hand-worked expected value (the metric arithmetic is right, independent of any model).
- An out-of-corpus question with all rerank scores below the floor contributes to `floor_separation` on the out-of-corpus side and is not counted as a recall hit.

### Real (gated, `through_real`; excluded from the fast run)

- Build `corpora/writing-focus` into a real pack (Qwen3), run `score()` with the real reranker over `eval/questions.json`, and write `eval/metrics.json`. Assert recall@5 is defined over all in-corpus questions and that removing the reranker changes recall@1 (the reranker is doing work). The numbers are reported as found, not tuned.

---

## done criteria

A committed held-out question set with source-grounded labels; a harness that scores a real pack on recall@k, MRR, nDCG, and answer-phrase presence and records the numbers; a calibrated floor from the in-corpus vs out-of-corpus separation. The circular `eval.py` is retired. The fast suite passes.

---

## notes

- Anti-circularity: each `answer_phrase` is a multi-word, distinctive line from the named book's own text, confirmed by grep against `corpora/writing-focus/` before retrieval — never a single topic token (the old set's `leader`/`observer`/`responsibilit` failure) and never a string read from ranked output.
- Document-grain recall is the robust primary metric for a multi-source pack; answer-phrase presence is the stricter secondary. nDCG uses binary relevance (the answer document) with the standard log discount.
- The old `eval.py` lives only in the job scratch directory (never committed); "retired" means `eval/` under the repo is the sole, non-circular harness from here. The note is recorded, nothing is deleted.
- The floor is calibrated on this pack's separation and recorded; it is one pack's evidence, not a universal constant — the ten-book pack's run may refine it.

---

## self-review checklist

- [x] Scope is one concept: a defensible measurement of retrieval, labels fixed from the source.
- [x] `context_files` covers the design's labeling rule, the retrieve surface, the models, and the corpus the questions are grounded in.
- [x] Signal contract: emits nothing; vocabulary untouched.
- [x] Artifact contract is gradable: the question set parses with grep-confirmed phrases, the `score()` surface, the recorded `metrics.json`, both pytest exit codes.
- [x] Observation contract present: deterministic metric-arithmetic check on a stub, and a gated real run that records numbers and shows the reranker moving recall@1.
- [x] Sprint sweet spot: the question set, one harness module, the recorded metrics, and a test; one concept.
