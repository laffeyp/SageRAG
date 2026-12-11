# Sprint 029 — the README and the operational surface

---

```yaml
---
id: 029
status: closed
phase: 3
pass_kind: functional
---
```

---

## scope

Write the README, the one artifact a professional tool cannot ship without and that StyleRAG does not have. It takes a new reader from `pip install .` to a served, queryable pack wired to an MCP client: install, `add` documents (with the content profile), `build`, `serve`, and the client wiring. It states the measured retrieval numbers honestly — document recall@5 and phrase recall per pack, and the per-query latency — and documents the refusal-floor knob (off by default, settable per deployment) and the content profiles.

Harden the served path's error surface with a test: a query-embed failure and a missing pack must return a clean error, not a crash. The paths exist (`QUERY_EMBED_FAILED`, `QUERY_UNANSWERED`); this sprint exercises them through the server.

One concept: a reader can run the product, and the server fails cleanly. Files: `README.md` (new) and a server error-path test.

Done when a new reader can go from install to a served query by following the README, and the error-path test passes.

---

## prerequisites

- 019 (installable), 025 (the recall numbers to quote), 026 (profiles to document), 028 (the full CLI including `remove`).

## context_files

- `stylerag-productionization-plan.md` stage 4, sprint 029.
- `stylerag/cli.py` — the command surface to document.
- `stylerag/server.py` — the serve command, the stderr contract, the degrade-without-torch behavior (sprint 017).
- `eval/metrics.json` — the recall numbers to quote.
- `signals/0.5.json` — `QUERY_EMBED_FAILED`, `QUERY_UNANSWERED` for the error-path test.

---

## signal contract

### Emits

- None new. The error-path test asserts existing tags (`QUERY_EMBED_FAILED`, `QUERY_UNANSWERED`). No vocabulary change.

### Invariants

- No `signals/*.json` change. The README states numbers that match `eval/metrics.json` as recorded, not rounded up.

---

## artifact contract

### Files created / modified

- `README.md` — install, add (with `--profile`), build, remove, serve, MCP-client wiring; the measured recalls and per-query latency; the refusal-floor and content-profile knobs.
- `tests/test_server.py` — an error-path test: a query-embed failure yields `QUERY_EMBED_FAILED` and a clean response; a missing pack yields `QUERY_UNANSWERED`; neither crashes the server.

### Content assertions

- `README.md` exists, over 1 KB, and contains a runnable command sequence from `pip install` to a `retrieve` call, plus a numbers section whose figures match `eval/metrics.json`.
- The README carries no attribution to any tool or model (hard rule; the project's own authorship).
- `tests/test_server.py` contains the error-path test asserting the two incident tags.

### Command exit codes

- `.venv/bin/python -m pytest tests/test_server.py -q` returns 0.
- The README's install-to-serve sequence runs in a clean venv (spot-checked; the serve step is confirmed to start and answer one query).

---

## observation contract

### Real (gated)

- Follow the README in a clean venv: `pip install .`, `add` a small document, `build`, `serve`, and retrieve one query through a real MCP `ClientSession`; the block comes back. Record that the printed numbers match `eval/metrics.json`.

### Deterministic (always runs)

- The server error-path test: inject an embedder that raises (→ `QUERY_EMBED_FAILED`, clean response) and query a pack name that is not built (→ `QUERY_UNANSWERED`); the server stays up.

---

## done criteria

A README that carries a reader from install to a served query and states the measured numbers honestly; a passing server error-path test; the numbers in the README matching `eval/metrics.json`. No tool or model attribution in the file.

---

## outcome (closed 2026-12-10)

`README.md` written: what StyleRAG is, requirements (Homebrew Python 3.11+, in-process Qwen3 + bge, Ollama only for figure captioning), `pip install .`, the full command sequence (`add` with `--profile` and the single-file grain, `build`, `packs`, `remove`, `inspect`, `serve`), MCP-client wiring, the content profiles, and the refusal-floor knob. The measured section states document recall@5 0.98 (sw-arch) and 0.96 (writing-focus), phrase recall@5 0.41/0.64 as the strict lower bound, and ~1.9s warm per-query served latency on the ten-book pack (Qwen3-0.6B + bge on MPS) — numbers matching `eval/metrics.json` and the latency measured this sprint. No tool or model attribution in the file (checked).

The served error paths are tested: `tests/test_server.py::test_call_retrieve_survives_embed_failure` drives a `BoomEmbedder` that raises, and the server returns a clean text response, emits `QUERY_EMBED_FAILED(pack_name="kn")`, and still terminates the run; the missing-pack path (`QUERY_UNANSWERED`) was already covered. Fast suite 133 green.

## notes

- The numbers quoted depend on 025/026/027 landing first, so this sprint runs after the quality stage settles; a README quoting stale numbers is worse than none.
- Keep the README plain: commands and facts, not marketing. The tone canon and the project's writing rules apply to committed prose.

---

## self-review checklist

- [x] Scope is one concept: a reader can run it, and the server fails cleanly.
- [x] `context_files` covers the command surface, the serve contract, and the numbers source.
- [x] Signal contract: no new tag; the error-path test uses existing incidents.
- [x] Artifact contract gradable: the README with a runnable sequence and matching numbers, the error-path test, two exit codes, no attribution.
- [x] Observation contract present: a clean-venv install-to-serve walk and a deterministic error-path test.
- [x] Sprint sweet spot: the README plus one server test; one concept.
