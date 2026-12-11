# Sprint 025 — answer retrieval measured against the labels

---

```yaml
---
id: 025
status: closed
phase: 3
pass_kind: functional
---
```

---

## scope

Measure whether retrieval surfaces the answer that is already labeled, against the held-out labels, with no model in the loop. Each question in the set carries its `answer_doc` and `answer_phrase`, written from the source before any retrieval ran, so the ground truth is known; a model judging the served passages would replace that fact with a guess, and making a model a reliable judge is its own hard problem the plan does not take on.

The exact-phrase hit is a strict lower bound — the authored phrase may sit in a different chunk than the relevant one retrieved. Add the looser ground-truth view: document recall@k, whether a served chunk comes from the `answer_doc`. The true answer-retrieval rate sits between the two, and both are deterministic.

One concept: report answer retrieval honestly against the labels, no judge. Files: `stylerag/evalharness.py` (add document recall@k), `eval/run.py` (report it).

Done when `eval/metrics.json` carries, per pack, exact-phrase recall@1/3/5 and document recall@1/3/5, computed from the labels with no model call.

---

## prerequisites

- 021 (packs), 022 (labeled set), 024 (pool ruled out).

## context_files

- `stylerag-productionization-plan.md` stage 3, sprint 025.
- `stylerag/evalharness.py` — `score()` and `_phrase_rank`; the fields each served row carries.
- `stylerag/retrieval.py` — the row shape, to confirm whether a served row exposes its source document; if it does not, surface the source path on the row.
- `eval/questions-*.json` — each in-corpus item's `answer_doc`.

---

## signal contract

### Emits

- None new. The harness drives `retrieve` (existing v0.5 tags). No vocabulary change.

### Invariants

- No `signals/*.json` change. No model runs in the eval path; the labels are the only oracle.

---

## artifact contract

### Files created / modified

- `stylerag/evalharness.py` — `score()` returns `document_recall_at` (1/3/5) beside `recall_at`, using each served row's source document and the question's `answer_doc`.
- `eval/run.py` — writes both recalls per pack into `eval/metrics.json`.
- If a served row does not carry its source document, `stylerag/retrieval.py` adds it (the chunk's `rel_path`), with a one-line test.

### Content assertions

- `score()` returns `document_recall_at` with keys 1/3/5, computed with no network call.
- `eval/metrics.json` carries, per pack, `recall_at` (phrase) and `document_recall_at`, each with 1/3/5.
- No module under the eval path imports an LLM client.

### Command exit codes

- `.venv/bin/python -m pytest tests/test_evalharness.py -q` returns 0 (the arithmetic test extended to document recall on the stub pack).
- `.venv/bin/python eval/run.py` returns 0 and writes both recalls.

---

## observation contract

### Deterministic (always runs, no network)

- On the stub pack with hand-worked labels, `document_recall_at` is correct: a question whose answer document is retrieved within k counts, one whose document is absent does not. Checked against a hand-computed value, like the existing phrase-recall arithmetic test.

### Real (the measurement)

- Run `eval/run.py` over both packs with the real embedder and reranker; record phrase recall and document recall at 1/3/5 per pack. The two bound the answer-retrieval rate from below and above.

---

## done criteria

Per-pack phrase recall and document recall at 1/3/5 in `eval/metrics.json`, computed from the labels with no model; the stub arithmetic test extended to document recall; the fast suite green.

---

## outcome (closed 2026-12-10)

Document recall added to `stylerag/evalharness.py` (`_doc_rank`, `document_recall_at`), reported by `eval/run.py`, recorded in `eval/metrics.json`; the stub arithmetic test extended; no model in the eval path. The two bounds, real embedder and reranker:

- `sw-arch` (n=176): phrase recall@5 0.41, document recall@5 0.98.
- `writing-focus` (n=25): phrase recall@5 0.68, document recall@5 0.92.

Finding: retrieval reaches the correct document in the served top 5 almost always (0.98 / 0.92), so the earlier 0.41 was largely the exact-phrase metric's strictness, not a retrieval failure. The true answer-retrieval rate is bracketed [0.41, 0.98] on `sw-arch`. Document recall is near-saturated and therefore a loose, non-discriminating bar; phrase recall is the number with headroom and the one sprint 026 targets (smaller prose chunks to rank the answer chunk higher within the right document). The reranker barely moves document recall (first-stage already finds the source) but nearly doubles phrase recall@5 on the prose pack (0.52 to 0.68). The embedder swap (027) looks unneeded.

## notes

- Models are not judges here. The held-out labels are the ground truth; the measurement is deterministic string and source matching against them. A reliable LLM grader would need its own design and validation, which is out of scope.
- Document recall is the looser bound and the one the acceptance bar reads (did retrieval reach the right source in the served top-k); phrase recall stays the strict lower bound, reported alongside.

---

## self-review checklist

- [x] Scope is one concept: answer retrieval against the labels, no judge.
- [x] `context_files` covers the harness, the row shape, and the labels.
- [x] Signal contract: no new tag; no model in the eval path.
- [x] Artifact contract gradable: `document_recall_at` in `score()` and `metrics.json`, both exit codes, no LLM import.
- [x] Observation contract present: a deterministic document-recall arithmetic test and a real recorded run.
- [x] Sprint sweet spot: document recall added to the harness and reported; one concept.
