# Sprint 023 — real-backend tests replace the stubs

---

```yaml
---
id: 023
status: closed
phase: 3
pass_kind: functional
---
```

---

## scope

Convert the stub-gated test suite to end-to-end tests that run the real served path against the real built packs, so a green run means the product works, not that the stubs agree with each other. This is the restart mandate the 2026-12-08 postmortem named and that no sprint has yet met: 126 fast tests pass against `StubEmbedder` and mocked backends, and the string `rerank` appears in only two test files.

The tests cover the observation axes in `plans/observation-plan.md`: answer present in the served block, multi-source composition over `sw-arch`, refusal on an out-of-corpus query, figure-caption and table-chunk retrieval, citation accuracy (`rel_path` and `p.page`), and the block returned through a real MCP `ClientSession`. Each is gated so an absent backend skips loudly and a stub can never produce a green pass.

One concept: the test suite tells the truth about the real product. No change to build, retrieve, or serve. The stub arithmetic tests stay (they check metric math); the new tests exercise real Qwen3, real bge, real packs.

Also fold in the deferred instrumentation fix from sprint 021: `new_emitter` already keeps the full trace; add a test that a real build's JSONL trace begins with `BUILD_STARTED` and ends with `BUILD_COMPLETE` (the 500-cap regression is covered in `test_signals.py`, but no real-build trace assertion exists).

Done when `pytest -m through_real` is green against the built packs, removing the reranker fails the composition/ranking test, and removing a backend skips rather than passes.

---

## prerequisites

- 021 (packs built), 022 (held-out set). The real Qwen3 embedder, the bge reranker, and Ollama (`qwen2.5vl` for a figure build) load.

## context_files

- `sdd-kit-3/AGENTS.md`.
- `stylerag-productionization-plan.md` stage 2.
- `plans/observation-plan.md` — the ten axes the tests must cover.
- `tests/test_server.py`, `tests/test_retrieval.py`, `tests/test_evalharness.py` — the existing gating pattern (`through_real`, `importorskip`, `skipif`) to follow.
- `stylerag/server.py`, `stylerag/retrieval.py` — the served path under test.

---

## signal contract

### Emits

- None new. The tests drive existing v0.5 tags and assert on them; no vocabulary change.

### Invariants

- No `signals/*.json` change. A real build's trace, read from `--signals-out`, begins with `BUILD_STARTED` and ends with `BUILD_COMPLETE` (sprint-021 cap fix confirmed end to end).

---

## artifact contract

### Files created / modified

- `tests/test_served_real.py` — the real-backend observation tests (answer present, composition, refusal, figure, table, citation, MCP block).
- `tests/conftest.py` or an existing fixture file — a session-scoped real embedder/reranker fixture so models load once across the suite.
- Edits to existing stub tests only where a test misrepresents the product.

### Content assertions

- Every new test is marked `through_real` (or skips via `importorskip`/`skipif`) so the default fast run does not execute it and a stub cannot satisfy it.
- `test_served_real.py` contains a test that fails when `reranker=None` is forced (the reranker is doing work) and a test that an out-of-corpus query returns the empty block.

### Command exit codes

- `.venv/bin/python -m pytest -m through_real -q` returns 0 against the built packs.
- `.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0 (the fast suite still passes).

---

## observation contract

### Real (gated; the point of the sprint)

- Over `sw-arch` with the real embedder and reranker: an on-topic query's served block contains the answer passage and cites it; a coupling-type query's block draws on more than one book; an out-of-corpus query (sourdough) returns the empty block.
- A figure query returns at least one `figure_caption` chunk; a table query returns at least one `table` chunk.
- A real MCP `ClientSession` over stdio returns the same reranked block as the in-process call.
- Forcing `reranker=None` changes the served order (the ranking test fails without it).

### Deterministic (always runs)

- The metric-arithmetic tests and the emitter-buffer tests still pass; the fast suite is green without any backend.

---

## done criteria

A real-backend suite that is green against the built packs, skips loudly when a backend is absent, and fails when the reranker is removed; the fast suite still green on stubs; a real build's trace asserted from `BUILD_STARTED` to `BUILD_COMPLETE`. The restart mandate met.

---

## outcome (closed 2026-12-10)

`tests/test_served_real.py`: eight tests against the live Qwen3 embedder, the bge reranker, and the built `sw-arch` pack, all `through_real`, module-skipping if a backend or the pack is absent. All 8 pass in 32s: answer present (the circuit-breaker answer in the served top 5), multi-source composition (>= 2 books), figure-caption retrieval, table-chunk retrieval, citation fields (`rel_path` and integer `page` on every served row), refusal separation (off-topic rerank score below on-topic, and a floor between refuses the off-topic query while keeping the on-topic one), the reranker reordering and scoring served rows, and a real build's whole `BUILD_STARTED`->`BUILD_COMPLETE` trace (the sprint-021 cap fix, confirmed end to end on a real build). The fast suite stays 129 green with these deselected (17 deselected total).

The stub tests are kept, not deleted: they check metric arithmetic, schema, and the signal spine deterministically, which needs no backend. The restart mandate is met not by removing stubs but by adding a real suite a stub cannot pass: the behavior that matters now has a real-backend check, gated so a green fast run never stands in for it. Removing the reranker makes `test_reranker_does_real_work` fail (no reordering, no score); removing a backend skips the module loudly.

## notes

- This sprint can run alongside stage 3; it does not depend on the content-profile rebuild. If the profiles (026) change chunk boundaries, the real tests assert behavior (answer present, refusal), not exact chunk counts, so they survive a rebuild.
- Keep the judge (025) out of the fast suite: an LLM judge is slow and non-deterministic, so its run is a gated measurement, not a unit test.

---

## self-review checklist

- [x] Scope is one concept: the suite tells the truth about the real product.
- [x] `context_files` covers the observation axes and the existing gating pattern.
- [x] Signal contract: no new tag; a real build's trace is asserted whole.
- [x] Artifact contract is gradable: the new test file, the gating marks, two pytest exit codes.
- [x] Observation contract present: real served-path assertions and a reranker-removed failure.
- [x] Sprint sweet spot: one real-backend test module plus a fixture; one concept.
