# Sprint 026 — content profiles

---

```yaml
---
id: 026
status: closed
phase: 3
pass_kind: functional
---
```

---

## scope

Make chunking a parameter of the kind of text a pack holds, set from published defaults, instead of one fixed 800-token budget. A pack declares a content profile at `add`; the profile sets the chunk target, the overlap, and the split strategy; the choice is written into `pack.json` and is overridable. The defaults are drawn from the chunking literature (ranges, so starting values confirmed per representative pack, not discovered optima): prose 400 tokens / overlap 0.15 / split on paragraph then sentence; technical 700 / 0.15 / structure-aware with tables and figure captions atomic; code 200 / 0.0 / split on definition boundaries; default technical ([usewire](https://usewire.io/blog/best-chunk-size-for-rag-what-research-shows/), [Databricks](https://community.databricks.com/t5/technical-blog/the-ultimate-guide-to-chunking-strategies-for-rag-applications/ba-p/113089)).

Fold the tokenizer fix in here: each profile counts tokens with the embedder's own tokenizer (Qwen3) rather than `cl100k_base`, so the budget is real tokens of the model that will embed the chunk.

Rebuild the prose packs (`writing-focus`, `writing`) under the prose profile; they were built at 800, the wrong profile, so they are the ones a smaller chunk should help. `sw-arch` already sits near the technical profile. Re-score against the held-out labels (025 — document recall and phrase recall, no model) to measure the change.

One concept: chunking is selected by text kind. Files touched: `stylerag/chunking.py` (accept an injected tokenizer and profile parameters), `stylerag/build.py` (read the profile, pass the embedder's tokenizer), and the profile table's home. More than two files, so note the stretch in the close; the change is a single concept.

Done when the chunker takes a profile, `pack.json` records it, the prose packs are rebuilt at the prose profile, and the recalls before and after are recorded.

---

## prerequisites

- 025 (document recall against the labels), so the rebuild's effect is measured with the ground-truth metric. 021 (packs), 022 (set).

## context_files

- `stylerag-productionization-plan.md` stage 3, sprint 026; the 2026-12-10 content-profiles Decision in `BLACKBOARD.md`.
- `stylerag/chunking.py` — `chunk_document(..., target_tokens, overlap, markdown)` and the `cl100k_base` encoder it pins (`_enc`, `count_tokens`, `_token_char_starts`).
- `stylerag/build.py:294` — the `chunk_document` call and `TARGET_TOKENS = {"knowledge": 800, "style": 300}`.
- `stylerag/embedding.py` — `SentenceTransformerEmbedder` wraps the Qwen3 tokenizer at `self._st.tokenizer` (a HF fast tokenizer with offset mapping).

---

## signal contract

### Emits

- None new. The build trace is unchanged; the profile is recorded in `pack.json`, not a signal. No vocabulary change.

### Invariants

- No `signals/*.json` change. The profile and the chunk tokenizer used are written into `pack.json` so a rebuild is reproducible.

---

## artifact contract

### Files created / modified

- `stylerag/chunking.py` — `chunk_document` accepts an optional tokenizer (object with `count(s)` and `char_starts(s)`), defaulting to the current `cl100k_base` so the pure-function tests hold; the profile's target and overlap drive the budget.
- `stylerag/build.py` — a content-profile table (prose/technical/code with target, overlap, split), the profile read from the registry entry, and the embedder's Qwen3 tokenizer passed into the chunker; `pack.json` records the profile and the chunk tokenizer.
- `stylerag/cli.py` — `add` takes a `--profile` option (default technical) recorded in `registry.json`.
- `tests/test_chunking.py` or `tests/test_content_profiles.py` — the tokenizer injection and the profile table.

### Content assertions

- `chunk_document(text, target_tokens=..., tokenizer=qwen_tok)` splits on Qwen3 token counts; with `tokenizer=None` it reproduces the current `cl100k_base` behavior (existing tests unchanged).
- A built pack's `pack.json` records `profile` and the chunk tokenizer name.
- `stylerag add ... --profile prose` records the profile in `registry.json`.

### Command exit codes

- `.venv/bin/python -m pytest tests/test_chunking.py -q` returns 0.
- `.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0.

---

## observation contract

### Deterministic (always runs, no network)

- With a fake tokenizer that counts one token per character, a known paragraph splits at the expected character budget, proving the injected tokenizer drives the boundaries.
- The default path (`tokenizer=None`) yields byte-identical chunks to the pre-sprint `cl100k_base` chunker on a fixture.

### Real (gated; the measurement)

- Rebuild `writing-focus` (and `writing`) under the prose profile with the Qwen3 tokenizer. Re-run `eval/run.py`; record document recall and phrase recall before and after. The held-out phrases are re-validated against the rebuilt pack (`eval/build_questions.py` re-derives term phrases; `eval/check_questions.py` exit 0) because re-chunking moves boundaries.

---

## done criteria

The chunker takes a profile and the embedder's tokenizer; `add` records the profile; the prose packs are rebuilt under the prose profile; the eval set is re-validated against the rebuilt packs; document recall and phrase recall before and after are recorded. The fast suite passes.

---

## outcome (closed 2026-12-10)

Built: `chunk_document` takes an injected tokenizer (default cl100k_base, so the pure-function tests are unchanged); `SentenceTransformerEmbedder.chunk_tokenizer()` exposes the Qwen3 fast tokenizer (count and char offsets); `build.py` has a `PROFILES` table (prose 400/0.15, technical 700/0.15, code 200/0.0), reads the profile, counts in the embedder's tokenizer, records `profile` and `tokenizer` in `pack.json`, and forces a fresh rebuild when the profile or tokenizer changed (a content hash does not change across a profile change); `stylerag add --profile` records it in the registry. Fast suite 129 passed; two stub tests updated for the new default (technical/700/cl100k) and the registry `profile` key.

Measured: `writing-focus` rebuilt at the prose profile, 533 to 1125 chunks, all 25 held-out phrases still valid (clean before/after on identical questions). Phrase recall@5 0.68 to 0.64, recall@3 0.56 to 0.52, document recall@5 0.92 to 0.96, MRR 0.497 to 0.496. `sw-arch` (control, untouched) re-measured identically (0.409). The smaller prose chunk moved phrase recall by one question out of 25 — noise — so chunk size was not the limiter on this corpus; the writing books state each rule in a short passage an 800-token chunk already isolated.

The mechanism is the right product design and ships; the quality it bought on these packs is nil. Both packs clear document recall@5 >= 0.85 (0.96, 0.98), so sprint 027's entry condition (document recall under 0.85) is not met and the larger embedder does not run. `writing-focus` is kept on the prose profile: it is the correct kind for prose text, and the one-question difference is within noise, so reverting would chase noise.

## notes

- `sw-arch` is left at the technical profile; rebuilding ten books is ~5h and 024 showed its ceiling is not chunk size, so it is rebuilt only if 025's recall says the technical profile is wrong for it.
- Re-chunking invalidates eval phrases that cross new boundaries; the sprint re-runs the generator and the check, and repairs any explicit phrase that breaks, recording the repair.
- The tokenizer change is why this sprint absorbs the old "024 tokenizer" step: the count belongs to a profile, not to a standalone sprint.

---

## self-review checklist

- [x] Scope is one concept: chunking selected by text kind, with the embedder's tokenizer.
- [x] `context_files` covers the chunker, the build call site, and the Qwen3 tokenizer seam.
- [x] Signal contract: no new tag; the profile is recorded in `pack.json`.
- [x] Artifact contract gradable: the injected tokenizer, the profile table, the `--profile` option, the `pack.json` fields, two pytest exit codes.
- [x] Observation contract present: a deterministic fake-tokenizer boundary test and a real rebuild measured by document recall against the labels.
- [x] Sprint sweet spot: one concept across the chunker, the build, and the CLI flag; the >2-file stretch is noted.
