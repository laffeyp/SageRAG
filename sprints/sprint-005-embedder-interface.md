# Sprint 005 — Embedder interface + adapters; purge hardcoded backend

---

```yaml
---
id: 005
status: closed
phase: 1
pass_kind: bridge
---
```

---

## scope

Author `stylerag/embedding.py` — the `Embedder` interface and its adapters — and correct the code that hardcodes Ollama/`nomic-embed-text`/`768`, so StyleRAG embeds through a backend-neutral interface with **Qwen3-Embedding** as the default model. `Embedder` is a `Protocol` with attributes `model: str` and `adapter: str` and a call `__call__(texts: list[str]) -> list[list[float]]`. Ship two adapters: `OllamaEmbedder` (HTTP `POST {base_url}/api/embed`, `base_url` from `OLLAMA_BASE_URL` env or `http://localhost:11434`), and `SentenceTransformerEmbedder` (in-process, lazy-imports `sentence_transformers`), plus `default_embedder()` returning a `SentenceTransformerEmbedder` for `Qwen/Qwen3-Embedding-0.6B`. Then: `build.py`'s `build_pack` takes an `Embedder` (dropping the `model=` string and the hardcoded `pack.json` `provider="ollama"`), and records `pack.json` `embedding = {model: embedder.model, adapter: embedder.adapter, dim: <from the vectors>}`; `schema.py`'s `create_schema(conn, dim)` makes `dim` required (no `768` default). Done when nothing in `stylerag/` hardcodes Ollama or `nomic-embed-text`, the Ollama adapter works against a model actually present on this machine (an integration test that skips when Ollama is down), and the full suite passes.

---

## prerequisites

- Sprints 0, 001–004.

---

## context_files

- `sdd-kit-3/AGENTS.md` (read in full).
- `stylerag-spec.md` §4 (the `Embedder` interface, Qwen3-Embedding default, adapters), §1 (`pack.json` `embedding` block, now `{model, dim, adapter}`).
- `BLACKBOARD.md ## Decisions` — the 2026-12-04 user decisions (StyleRAG is provider-neutral; the client is any tool-using model) and the agent-resolved Qwen3-Embedding choice; and the drift entry naming the exact hardcoded code to fix.
- `WORKING_AGREEMENT.md` — the Embedder/Generator adapter registry and bridge section; the `.venv` interpreter; the observation/e2e harness (tests run on real backends present, skip when absent).
- The code to change: `stylerag/build.py`, `stylerag/schema.py`, `stylerag/signals.py`; the tests `tests/test_schema.py`, `tests/test_build_e2e.py`.

The builder may read more of the kit but need not.

---

## bridge note

The Ollama `/api/embed` request/response is one adapter's contract. Confirm it against the running Ollama on this machine (`curl http://localhost:11434/api/tags` lists the models present; pick one embedding-capable model actually installed — e.g. `embeddinggemma-2:latest` — to prove the adapter). Update the WORKING_AGREEMENT "Embedder/Generator adapters" bridge note with the verified request/response shape. Do NOT pip-install `torch`/`sentence_transformers` and do NOT pull new Ollama models; the in-process adapter lazy-imports and its test skips when the import is unavailable.

---

## signal contract

### Emits

None directly. `build.py` already emits `EMBED_BATCH_REQUESTED`/`RETURNED`/`EMBED_FAILED`; after this sprint the `model` field on those tags is `embedder.model` (no longer a hardcoded default). The Signal Report's own `signal_trace` for this sprint is the build-run trace from the updated e2e test.

### Consumes

- `signals/0.1.json` via the emitter; `stylerag/schema`, `stylerag/chunking`.

### Invariants

- No module under `stylerag/` contains the string `nomic-embed-text` or hardcodes `provider="ollama"` or a `dim` of `768` as a default.
- The build-run trace is unchanged in shape; only the `model` payload value now comes from the embedder.
- `signals/0.1.json` is not modified.

---

## artifact contract

### Files created

- `stylerag/embedding.py`
- `tests/test_embedding.py`

### Files modified

- `stylerag/build.py` — `build_pack(*, pack_name, pack_type, source_dir, pack_path, emit, embedder)`; drop the `model=` string param and the hardcoded `provider`; `pack.json` `embedding = {"model": embedder.model, "adapter": embedder.adapter, "dim": dim}`; the `EMBED_BATCH_*` signals carry `model=embedder.model`.
- `stylerag/schema.py` — `create_schema(conn, dim)` with `dim` required (remove the `=768` default).
- `tests/test_schema.py` — pass an explicit `dim` (any value, e.g. 768 as a test fixture value, not a model pin).
- `tests/test_build_e2e.py` — the stub becomes an `Embedder`-shaped object with `.model` (e.g. `"stub"`), `.adapter` (`"stub"`), and `__call__`; `build_pack` called with it; assertions that referenced `nomic-embed-text` now reference the stub's model.
- `WORKING_AGREEMENT.md` — the Ollama adapter bridge note, verified.

### Content assertions

- `stylerag/embedding.py` defines `Embedder` (Protocol with `model`, `adapter`, `__call__`), `OllamaEmbedder`, `SentenceTransformerEmbedder`, and `default_embedder()` returning a `SentenceTransformerEmbedder` for `Qwen/Qwen3-Embedding-0.6B`.
- `grep -rn "nomic-embed-text" stylerag/` returns nothing; `grep -rn '"ollama"' stylerag/build.py` returns nothing (the adapter name `"ollama"` lives only in `OllamaEmbedder`); `create_schema` has no `dim` default.
- `tests/test_embedding.py` has: a unit test for `OllamaEmbedder` that monkeypatches the HTTP call (no network) and checks the request shape and response parsing and the `model`/`adapter` attributes; an integration test that embeds against the real Ollama with an installed model and `pytest.skip`s if Ollama is unreachable; and a `SentenceTransformerEmbedder` test that `pytest.skip`s if `sentence_transformers` is not importable.

### Command exit codes

- `.venv/bin/python -m pytest` returns 0 (all sprints, with integration tests skipping as needed).
- `grep -rn "nomic-embed-text" stylerag/ ; test $? -ne 0` — i.e. the grep finds nothing.

---

## observation contract

`pass_kind: bridge` touching a real backend. The proof is that the Ollama adapter embeds real text on this machine and the build pipeline runs through it.

### Expected behaviour

- `OllamaEmbedder(model=<an installed model>)("hello", ...)` returns one float vector per input of a consistent dimension, against the running Ollama; the test skips cleanly if `/api/tags` is unreachable.
- A `build_pack` run over `tests/fixtures/knowledge/` driven by `OllamaEmbedder` (integration, skip-if-down) writes a real `pack.db`, and the trace's `EMBED_BATCH_RETURNED.dim` equals the installed model's dimension and `pack.json` `embedding.model`/`adapter` record that model and `"ollama"`.
- The deterministic stub `build_pack` e2e (sprint 004, now using the `Embedder`-shaped stub) still passes and still asserts the full `BUILD_STARTED`→`BUILD_COMPLETE` trace.

### Expected log substrings / signals

The build-run trace as in sprint 004, with `EMBED_BATCH_REQUESTED.model` equal to the embedder's model (the stub's model in the deterministic test, the installed model in the integration test).

---

## done criteria

`stylerag/embedding.py` defines the `Embedder` interface with an Ollama adapter and an in-process Qwen3-Embedding adapter; `build.py`/`schema.py`/the tests no longer hardcode Ollama, `nomic-embed-text`, or a 768 default; the Ollama adapter embeds real text against a model installed on this machine (integration test, skip-if-down); and the full suite passes under `.venv`.

---

## notes

- `build_pack` gets `dim` from the returned vectors (it already does), so the embedder needs only `model` and `adapter` attributes plus `__call__`; `dim` flows from the vectors into `create_schema` and `pack.json`.
- `OllamaEmbedder` uses stdlib `urllib.request` (no new HTTP dependency). `base_url` resolves `explicit arg → OLLAMA_BASE_URL env → http://localhost:11434` (the container-friendly seam from ADDENDUM D3).
- The default model is `Qwen/Qwen3-Embedding-0.6B` via `sentence_transformers`; do not install `torch`/`sentence_transformers` or download the model in this sprint — the class lazy-imports and its test skips when unavailable. The live integration proof uses the Ollama adapter with a model already pulled here.
- Do not author the CLI, retrieval, server, or profile generator here. One concept: the embedding backend behind an interface, and removing the hardcoded backend from existing code.

---

## self-review checklist

- [x] Scope is concrete: the `Embedder` interface + two adapters, and the purge of hardcoded backend from `build.py`/`schema.py`/tests.
- [x] `context_files` covers the user decisions, the drift entry, and every file changed.
- [x] Signal contract: no new tags; the `model` payload now comes from the embedder; vocab untouched.
- [x] Artifact contract is gradable: grep assertions prove the purge; the commands run under `.venv`; integration tests skip cleanly.
- [x] Observation contract: the Ollama adapter embeds real text on this machine, and the stub e2e still asserts the full trace.
- [x] Sprint sweet spot: one new module plus the correction of the hardcoded backend across the files that carry it; one concept (the embedding interface).
