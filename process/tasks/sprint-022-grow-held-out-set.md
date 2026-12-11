# Sprint 022 — grow the held-out question set to a few hundred pairs

---

```yaml
---
id: 022
status: closed
phase: 3
pass_kind: functional
---
```

---

## scope

Grow the held-out question set from twelve to at least two hundred in-corpus question/answer pairs, across the two packs that will carry the quality work: `writing-focus` (three books) and `sw-arch` (ten books). Each in-corpus pair names the document that answers it and a distinctive answer phrase. The phrase is a verbatim, multi-word span of that document's own extracted text — sourced from the pack's `chunks.text`, which is exactly what the harness searches — so a correct retrieval is detectable and a loose single topic token (the `leader`/`observer` failure of the retired `eval.py`) never appears. The question is a natural paraphrase that does not contain its answer phrase, so a hit is retrieval, not a keyword echo. Each pack also gets out-of-corpus questions for the refusal separation.

Labels are written before any retrieval is run and are never adjusted to improve a score. This is the sprint the postmortem bears on most: a question set fit to the output is worse than none.

One concept: a defensible, few-hundred-pair measurement set. No change to build, retrieve, or serve. `eval/run.py` is extended to score both packs; the harness (`stylerag/evalharness.py`) is unchanged.

Done when `eval/questions-writing-focus.json` and `eval/questions-sw-arch.json` together hold at least two hundred in-corpus pairs with phrases confirmed present in their named document's chunk text, plus out-of-corpus items per pack; `eval/run.py` scores both packs and records `eval/metrics.json`; and an automated check confirms every in-corpus phrase is present in its document and absent from its own question.

---

## prerequisites

- 021. All five packs are built; `writing-focus` (533 chunks) and `sw-arch` (6244 chunks) are the two measured here.

## context_files

- `sdd-kit-3/AGENTS.md`.
- `stylerag-productionization-plan.md` — stage 1, sprint 022.
- `stylerag/evalharness.py` — `score()` and `_phrase_rank` (case-insensitive substring of `answer_phrase` in a retrieved chunk's `text`); the metric is answer-passage retrieval, any document.
- `eval/run.py` — reads a question file's `pack` and scores it; extended here to score both packs.
- `eval/questions.json` — the existing twelve-question writing-focus set, the schema and quality bar to match and grow.

---

## signal contract

### Emits

- None new. The harness drives `retrieve` (existing v0.5 tags) and scores the result. No vocabulary change (34 tags, v0.5).

### Invariants

- Every in-corpus label is fixed before any retrieval is run against the pack, and committed; no label is changed to move a number.
- No `signals/*.json` change.

---

## artifact contract

### Files created / modified

- `eval/questions-writing-focus.json` — the grown writing-focus set (supersedes `eval/questions.json`, which is kept on disk per no-deletions).
- `eval/questions-sw-arch.json` — the sw-arch set.
- `eval/run.py` — scores every `eval/questions-*.json` and writes a per-pack `eval/metrics.json`.
- `eval/check_questions.py` — the automated label check (phrase present in its document's chunk text, phrase absent from its own question, counts).
- `eval/metrics.json` — the recorded run for both packs.

### Content assertions

- The two question files together hold at least 200 items with `in_corpus: true`, split across both packs, and at least 5 `in_corpus: false` items per pack.
- `eval/check_questions.py` exits 0: for every in-corpus item, `answer_phrase` (lowercased) is a substring of some chunk's text in `answer_doc` within that pack, and is not a substring of its own `question`.
- `eval/metrics.json` carries a `recall_at`/`mrr`/`ndcg`/`floor_separation` block for each of the two packs and names the embedder and reranker.

### Command exit codes

- `.venv/bin/python eval/check_questions.py` returns 0.
- `.venv/bin/python -m pytest tests/test_evalharness.py -q` returns 0 (the harness is unchanged; its arithmetic test still holds).

---

## observation contract

### Deterministic (always runs, no network)

- `eval/check_questions.py` opens each pack's `pack.db`, and for every in-corpus item confirms the phrase is present in a chunk of the named document and absent from the question; it reports the per-pack in-corpus and out-of-corpus counts. This is the anti-circularity gate and it needs no model.

### Real (gated / run once; the measurement)

- `eval/run.py` scores both packs with the real Qwen3 embedder and the bge reranker, with and without the reranker, and writes `eval/metrics.json`. The numbers are recorded as found, not tuned. (This is the current retrieval quality on an honest set; stage 3 improves it.)

---

## done criteria

Two committed question files holding at least two hundred source-grounded in-corpus pairs plus out-of-corpus items, across `writing-focus` and `sw-arch`; an automated check that every phrase is in its document and absent from its question, exit 0; `eval/run.py` scoring both packs into `eval/metrics.json`. The numbers stand as measured.

---

## notes

- Phrases are sourced from `chunks.text` (the extracted text the harness searches), not from a separate `pdftotext`, so a phrase cannot fail to match because Docling hyphenated or respaced a word. Sourcing a distinctive phrase from a document's full text is labeling from the corpus; it is not reading the phrase off ranked output, which is the circularity the retired `eval.py` committed.
- The two packs are scored separately because a pack composes across its own documents; one combined set would mix two corpora.
- The set is grown once, here, and then frozen. Stage 3 tunes retrieval against it; if a later finding shows a bad label, the fix is recorded, not a quiet edit.

---

## self-review checklist

- [x] Scope is one concept: a few-hundred-pair, source-grounded measurement set across the two packs.
- [x] `context_files` covers the harness matching rule, the runner, and the existing set's schema.
- [x] Signal contract: emits nothing; vocabulary untouched.
- [x] Artifact contract is gradable: ≥200 in-corpus items, the check script exit 0, the per-pack metrics block, two exit codes.
- [x] Observation contract present: a deterministic anti-circularity check (no model) and a real scored run recording the numbers.
- [x] Sprint sweet spot: the two question files, the runner extension, the check script, the recorded metrics; one concept.
