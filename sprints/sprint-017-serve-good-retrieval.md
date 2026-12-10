# Sprint 017 — serve the good retrieval

---

```yaml
---
id: 017
status: closed
phase: 3
pass_kind: functional
---
```

---

## scope

Make the MCP server return the good retrieval the project already knows how to compute. `retrieve` accepts a `reranker` and a `rerank_min_score` floor and, given them, reorders the fused candidates by a cross-encoder and drops everything below the floor (the refusal). The server never passes them (`server.py:99` calls `retrieve` with no reranker), so over MCP a client gets the un-reranked order and the pack never refuses. This sprint wires the reranker and the floor into the served path: `ServerState` holds a `Reranker`, `serve()` constructs the default one once, and `handle_call_tool` passes it and the floor into `retrieve`.

One concept: the served path reranks and refuses. No change to the build, the vocabulary, or `retrieve`'s own logic — only what the server hands it. This is step 4 of `stylerag-productionization-design.md` §3 and, per the 2026-12-09 resequence (`BLACKBOARD.md ## Decisions`), the first phase-3 sprint after the durable foundation because it is what makes the product good for a user and depends on nothing else.

Done when a real MCP `ClientSession` `tools/call` of `retrieve` on an on-topic query returns the reranked top passage (an order the fused ranking alone does not produce) and an off-topic query returns the empty `(no relevant passage found in this pack)` block — both through the server, not a test script calling `retrieve` by hand.

---

## prerequisites

- 015 (git), 016 (corpus manifest). Independent of 018 (incremental build).
- `stylerag/reranking.py` (`Reranker`, `CrossEncoderReranker`, `default_reranker`) and the `reranker`/`rerank_k`/`rerank_min_score` path in `retrieve` — both already on disk.

---

## context_files

- `sdd-kit-3/AGENTS.md`.
- `stylerag-productionization-design.md` §1.4 (the served pipeline; the reranker and floor are stages of the one served path, not an add-on) and §4 (the floor is an unvalidated 0.1 and `rerank_k` is bounded by latency — kept modest here).
- `stylerag/server.py` — `ServerState`, `handle_call_tool` (the `retrieve` call at line ~99), `serve()`, `build_server`.
- `stylerag/retrieval.py` — `retrieve(..., reranker=None, rerank_k=30, rerank_min_score=0.1, ...)` and the rerank block (lines ~195–210): with a reranker it fetches the fused top `rerank_k`, scores, sorts, and keeps rows at or above the floor.
- `stylerag/reranking.py` — `default_reranker()` returns a `CrossEncoderReranker` (lazy `sentence-transformers`; raises `ImportError` if torch is absent); a `Reranker` is any `__call__(query, passages) -> list[float]`.
- `stylerag/blocks.py` — the empty block `(no relevant passage found in this pack)` emitted as `CONTEXT_BLOCK_BUILT(chunk_count=0)` when no row clears the floor.
- the existing server end-to-end test (a real `ClientSession` over `stdio_client`, with a `StubEmbedder` and packs built in a temp dir) — the harness this sprint extends.

---

## signal contract

### Emits

- None new. The served `retrieve` continues to emit its existing v0.4 tags; the rerank reorders rows and the floor drops them, and the refusal is already observable as `CONTEXT_BLOCK_BUILT(chunk_count=0)`. The `RESULTS_RERANKED` trace tag is a deferred v0.5 observability item (design §4), not required to serve good retrieval, and is not added here.

### Invariants

- No `signals/*.json` modified (33 tags, v0.4 intact).
- `retrieve`'s logic is unchanged; only the arguments the server passes change.

---

## artifact contract

### Files modified

- `stylerag/server.py`:
  - `ServerState.__init__` gains `reranker=None` and stores it; `rerank_min_score` kept at `retrieve`'s default unless overridden.
  - `handle_call_tool` passes `reranker=state.reranker` into `retrieve` (and `rerank_min_score` if `ServerState` carries one).
  - `serve()` constructs the reranker once via `default_reranker()`; on `ImportError` (no torch) it prints one stderr line and leaves the reranker `None` (the server still runs, serving the un-reranked order — a loud, not silent, degradation), then passes it to `ServerState`. `serve()` and `build_server` accept an injected reranker for tests.
- the existing server end-to-end test file — add the two tests below.

### Content assertions

- `stylerag/server.py`: `ServerState` has a `reranker` attribute; `handle_call_tool`'s `retrieve(...)` call includes `reranker=`; `serve()` references `default_reranker`.
- No new signal tag in any `signals/*.json`.

### Command exit codes

- `.venv/bin/python -m pytest <the server test file> -q` returns 0.
- `.venv/bin/python -m pytest -k "not kleppmann and not real_ollama and not through_real"` returns 0.

---

## observation contract

### Deterministic (always runs; `StubEmbedder` + an injected stub reranker, no network, no torch)

- Build a small pack in a temp dir with a `StubEmbedder`. Inject a stub `Reranker` that scores by a rule making the reranked top passage differ from the fused top (e.g. scores the passage whose text contains the query's key term highest). Drive the server through a real `ClientSession` `tools/call`. Assert the returned block's first citation is the rerank-chosen passage, not the fused-top one — proving the server reranked.
- With the same server, an off-topic query whose stub scores are all below the floor returns the `(no relevant passage found in this pack)` block — proving the server refuses through the served path.
- A control: with `reranker=None` injected, the same on-topic query returns the fused order (no refusal) — proving the two tests above exercise the reranker, not something else.

### Real (gated, `through_real`; excluded from the fast run)

- `serve()` with the real `default_reranker()` (bge-reranker-v2-m3) against a real built pack: an on-topic query returns a reranked passage and an off-topic query returns the empty block, through a real `ClientSession`.

---

## done criteria

The MCP server reranks and refuses: a real client's on-topic `retrieve` returns the reranked top passage and an off-topic one returns the empty block. No vocabulary change; `retrieve`'s logic untouched; the fast suite passes.

---

## notes

- `rerank_min_score` stays at `retrieve`'s current 0.1 default — an unvalidated floor (design §4); sprint 020's held-out eval set calibrates it. This sprint wires the mechanism, it does not tune the number.
- `rerank_k` stays at 30 (not pushed to 100): the reranker runs in-process on CPU/MPS, and 30 keeps a served call within a few seconds (design §4 latency note).
- Graceful degradation on missing torch is a deliberate choice recorded at close: the server serves rather than crashes a client, and says so on stderr. A deployment that wants reranking guaranteed installs `sentence-transformers`; packaging (019) pins it.
- The stub reranker is gated to tests (injected), never shipped — the same env-gated-mock discipline as the `StubEmbedder` (BLACKBOARD 2026-12-04 decision; technique #48).

---

## self-review checklist

- [x] Scope is one concept: the served path reranks and refuses. No build/vocabulary/`retrieve`-logic change.
- [x] `context_files` covers the server, the retrieve rerank block, the reranker factory, the empty-block emission, and the server test harness.
- [x] Signal contract: emits nothing new; vocabulary untouched; refusal observable as the existing `CONTEXT_BLOCK_BUILT(chunk_count=0)`.
- [x] Artifact contract is gradable: the `ServerState.reranker`, the `retrieve(reranker=...)` call, the `default_reranker` construction, the no-new-tag check, both pytest exit codes.
- [x] Observation contract present (`pass_kind: functional`): stub-reranker reranked-order and refusal through a real `ClientSession`, a `reranker=None` control, and a gated real-reranker test.
- [x] Sprint sweet spot: `server.py` plus its test; one concept.
