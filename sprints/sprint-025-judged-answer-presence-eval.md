# Sprint 025 — judged answer-presence eval

---

```yaml
---
id: 025
status: superseded
phase: 3
pass_kind: functional
---
```

> **Superseded 2026-12-10.** Models are not judges. This card proposed an LLM judge
> (`llama3:8b`) to rule whether served passages answer a question; the model ruled a
> passage that explicitly defines the circuit breaker as "answer absent," and the
> approach was dropped. It is replaced by `sprint-025-answer-retrieval-against-labels.md`,
> which measures against the held-out labels with document recall@k and phrase recall,
> no model in the loop. Kept for the record (see the no-LLM-judge Decision on the blackboard).

---

## scope

Measure retrieval quality with the instrument the field uses, not the one it warns against. Exact-chunk recall@k scores whether one hand-picked chunk was retrieved, not whether the served passages let a reader answer the question; retrieval metrics "measure whether retrieved documents are relevant to the query, but not whether the LLM can actually use them to produce a correct answer" ([RAGAS evaluation](https://www.datacamp.com/tutorial/rag-evaluation-with-ragas)). Sprint 024 showed the exact-chunk number (`sw-arch` recall@5 0.41) is confounded with this strictness.

Add an LLM judge from a family disjoint from the embedder (`llama3:8b`, local via Ollama; the embedder is Qwen3, per design 1.7's disjoint-family rule). For each in-corpus question, retrieve the served top passages (real embedder, real reranker), show the judge the question and those passages, and have it rule whether the passages contain enough to answer. The judged answer-presence rate per pack is the trustworthy quality number.

One concept: a defensible quality verdict. No change to build, retrieve, or serve.

Done when `eval/metrics.json` carries a judged answer-presence rate per pack and it is settled whether `sw-arch`'s 0.41 is a metric artifact or a true failure.

---

## prerequisites

- 021 (packs), 022 (held-out set). Ollama serves `llama3:8b`.

## context_files

- `stylerag-productionization-plan.md` stage 3, sprint 025.
- `stylerag/evalharness.py` — the served-path call shape (`retrieve(..., reranker, top_m)` and the `text` field of each row).
- `stylerag/retrieval.py` — `retrieve` and its row fields.
- `plans/observation-plan.md` — the answer-utility axis.

---

## signal contract

### Emits

- None new. The judge reads `retrieve`'s output; no vocabulary change.

### Invariants

- The judge model is disjoint from the embedder family (`llama3:8b` vs Qwen3), so the judge does not grade its own family's embeddings.
- The judge prompt rules YES only when the passages explicitly contain the information; the prompt and model are recorded with the numbers.

---

## artifact contract

### Files created

- `eval/judge.py` — `judge_answer_present(question, passages, model) -> bool` via Ollama `/api/chat` (stdlib urllib, temperature 0), and a runner that retrieves the served top passages per question, judges them, and writes the per-pack judged rate into `eval/metrics.json` (a `judged` block) and a transcript to `eval/judged.json`.

### Content assertions

- `eval/judge.py` defines `judge_answer_present(...)` returning a bool and names the judge model.
- `eval/metrics.json` gains a `judged` block per pack: the answer-presence rate, the judge model, the served `top_m`, and the question count.
- `eval/judged.json` records, per question, the judge's YES/NO and the served passage ids, so a human can audit a sample.

### Command exit codes

- `.venv/bin/python eval/judge.py` returns 0 and writes the two files.

---

## observation contract

### Deterministic (always runs, no network)

- `judge_answer_present` parses a stubbed Ollama response: a reply beginning "YES" returns True, "NO" returns False, and a malformed reply returns False (a non-answer is not a pass). This runs with a monkeypatched HTTP call, no model.

### Real (gated; the measurement)

- Run the judge over both packs' in-corpus questions against the served top passages with the real embedder and reranker. Record the judged answer-presence rate per pack. Hand-audit at least ten judgments against the passages to confirm the judge is strict, and note the audit in the sprint close.

---

## done criteria

A per-pack judged answer-presence rate in `eval/metrics.json`, an auditable transcript in `eval/judged.json`, and a stated conclusion: is `sw-arch`'s low exact-chunk recall a metric artifact (judged rate high) or a true failure (judged rate also low). The fast suite still passes.

---

## notes

- The judge is an evaluation instrument, not product runtime; it lives in `eval/`, not `stylerag/`, and never enters the served path.
- An LLM judge is itself imperfect; the hand-audit of a sample is the check on the judge, and the judge model and prompt are recorded so the number is reproducible and contestable.
- Judge the served `top_m` (default 5) so the number is comparable to recall@5.

---

## self-review checklist

- [x] Scope is one concept: a defensible quality verdict via a judged metric.
- [x] `context_files` covers the served-path shape and the answer-utility axis.
- [x] Signal contract: no new tag; judge disjoint from the embedder family.
- [x] Artifact contract gradable: the judge surface, the `judged` block, the transcript, one exit code.
- [x] Observation contract present: a deterministic parse test and a real gated run with a hand-audit.
- [x] Sprint sweet spot: one eval module and its recorded output; one concept.
