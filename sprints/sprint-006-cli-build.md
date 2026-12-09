# Sprint 006 — CLI: `stylerag add` + `stylerag build` (real end-to-end build)

---

```yaml
---
id: 006
status: closed
phase: 1
pass_kind: functional
---
```

---

## scope

Author `stylerag/cli.py` and `stylerag/__main__.py` so `python -m stylerag` runs the build step from the command line (spec §2). `stylerag add <type> <dir> --name <name>` writes a registry entry (no build) — `name → {type, dir}` — to a `registry.json` at the project root. `stylerag build [<name>]` reads the registry, and for each pack (or the one named) calls `build_pack` with an embedder selected by `--embed <adapter:model>`, writing the pack under `packs/<name>.<type>/`; with `--signals-out <path>` it dumps the run's signal trace to JSONL via `stylerag.signals.dump_jsonl`. Exit codes per spec §2: `0` all clean, `2` some source files skipped, `1` unrecoverable (missing dir, embedding backend unreachable, unknown pack name). Done when `python -m stylerag add knowledge <dir> --name demo` then `python -m stylerag build demo --embed ollama:embeddinggemma-2:latest --signals-out <trace>` builds a real `pack.db` and the end-to-end test (driving the real CLI by subprocess, skip-if-Ollama-down) asserts the pack artifacts and the captured JSONL trace.

---

## prerequisites

- Sprints 0, 001–005.

---

## context_files

- `sdd-kit-3/AGENTS.md` (read in full).
- `stylerag-spec.md` §2 (the CLI commands and exit codes), §1 (pack layout, `pack.json`).
- `stylerag/build.py` (`build_pack(*, pack_name, pack_type, source_dir, pack_path, emit, embedder)`), `stylerag/embedding.py` (`OllamaEmbedder`, `SentenceTransformerEmbedder`, `default_embedder`), `stylerag/signals.py` (`new_emitter`, `dump_jsonl`).
- `WORKING_AGREEMENT.md` (the `.venv` interpreter; the Observation/e2e harness — tests run on the real backend present, skip when absent; the Embedder adapters).
- `BLACKBOARD.md ## Decisions` (StyleRAG is the back end; the client is any tool-using model; Qwen3-Embedding is the default model; the embedder is selectable).
- `sdd-kit-3/example/src/wordcount/__main__.py` (the CLI entrypoint + exit-code pattern).

The builder may read more of the kit but need not.

---

## signal contract

### Emits

- Transitively, the build-run tags from `build.py` (`BUILD_STARTED` … `BUILD_COMPLETE`) — the CLI constructs the emitter (`new_emitter()`) and passes `emit` into `build_pack`.
- `SOURCE_REGISTERED` (`name`, `pack_type`, `dir_path`) — emitted by `add`.
- `PACKS_LISTED` / `TRACE_READ` are NOT in this sprint (`packs` and `inspect last` are the next sprint).

### Consumes

- `build.py`, `embedding.py`, `signals.py`; the registry file.

### Invariants

- The CLI selects the embedder; it does not hardcode a backend. `--embed <adapter:model>` chooses it (`ollama:<model>` → `OllamaEmbedder`; `st:<model>` → `SentenceTransformerEmbedder`); no `--embed` uses `default_embedder()` (in-process Qwen3-Embedding).
- `add` writes the registry only; it builds nothing and emits `SOURCE_REGISTERED`.
- `signals/0.1.json` is not modified.

---

## artifact contract

### Files created

- `stylerag/cli.py`
- `stylerag/__main__.py`
- `tests/test_cli_e2e.py`

### Files modified

- None.

### Content assertions

- `stylerag/cli.py` defines `def main(argv=None) -> int` dispatching `add`, `build`.
- `stylerag/__main__.py` has `if __name__ == "__main__": sys.exit(main())`.
- `add` writes/updates `registry.json` mapping `name → {"type": ..., "dir": ...}` and emits `SOURCE_REGISTERED`.
- `build` resolves the embedder from `--embed <adapter:model>` (default `default_embedder()`), calls `build_pack` per registered pack, and returns the spec §2 exit code.
- `--signals-out <path>` writes the run trace as JSONL (one object per signal).

### Command exit codes

- `.venv/bin/python -m pytest tests/test_cli_e2e.py -v` returns 0 (the real-CLI build test runs against Ollama, or skips if Ollama is unreachable).
- `.venv/bin/python -m pytest` returns 0 (sprints 001–005 still pass).

---

## observation contract

This is the Phase-1 integration proof (technique #16): the real CLI builds a pack end to end on this machine.

### Driving steps (by subprocess, in the test)

- `python -m stylerag add knowledge <tmp fixture dir> --name demo` (cwd a tmp project dir); assert exit 0 and a `registry.json` entry.
- `python -m stylerag build demo --embed ollama:embeddinggemma-2:latest --signals-out <tmp>/trace.jsonl`; skip the test if `http://localhost:11434/api/tags` is unreachable or the model is absent.

### Expected behaviour

- `build` exits 2 (the fixture dir includes a binary file that is skipped) or 0 (if the fixtures are all text), matching the skip count.
- A real `packs/demo.knowledge/pack.db` exists with `chunks` rows and one `vec_chunks` vector per chunk; `pack.json` records `embedding = {model: embeddinggemma-2:latest, adapter: ollama, dim: <n>}`.
- `trace.jsonl` holds the build-run trace: first line `BUILD_STARTED`, last line `BUILD_COMPLETE`, with `EMBED_BATCH_REQUESTED.model == embeddinggemma-2:latest`. Assert with `assert_signal` over the re-read trace or by parsing the JSONL.

### Expected log substrings / signals

- `add` run emits `SOURCE_REGISTERED`; the test can capture it via `--signals-out` on `add` if supported, or assert the `registry.json` entry directly.

---

## done criteria

`python -m stylerag add` registers a source dir, and `python -m stylerag build <name> --embed ollama:<model>` builds a real pack from it on this machine with the trace dumped to JSONL; exit codes follow spec §2; the end-to-end test drives the real CLI and asserts the pack and the trace; the full suite passes.

---

## notes

- Registry location (agent-resolved, settle and record): `registry.json` at the project root (cwd), mapping `name → {type, dir}`. The spec says `add` "writes an entry"; it does not name the file. Keep the registry read/write inside `cli.py` (do not add a separate module this sprint).
- `--embed <adapter:model>` grammar: `ollama:<model>` (e.g. `ollama:embeddinggemma-2:latest` — note the model itself contains a colon, so split on the first colon only), `st:<hf-model-id>`, or omitted for `default_embedder()`. Record the grammar in `cli.py`'s help and a Decision.
- `--signals-out` is optional and side-effect-only (TECHNIQUES §2 CLI). The build's main path does not depend on it.
- The default embedder (`default_embedder()`, in-process Qwen3-Embedding) needs `sentence-transformers`, which is not installed here; the e2e test therefore drives `--embed ollama:...`. A plain `stylerag build` with no `--embed` and no `sentence-transformers` installed should fail with the clear ImportError from `SentenceTransformerEmbedder`, not a traceback from elsewhere.
- Do not author `stylerag packs`, `stylerag inspect last`, the retrieval path, or the server here. One concept: the build CLI (`add` + `build`). `packs`/`inspect` are the next sprint.

---

## self-review checklist

- [x] Scope is concrete and bounded: `cli.py` + `__main__.py`, one concept (the build CLI), proven by a real-CLI end-to-end test.
- [x] `context_files` covers `build_pack`, the embedder adapters, the signal spine, and the exit-code pattern.
- [x] Signal contract: `add` emits `SOURCE_REGISTERED`; `build` fires the build-run trace transitively; no new vocabulary.
- [x] Artifact contract is gradable: the `main` signature, the registry entry, the exit codes, the `--signals-out` JSONL; commands run under `.venv`.
- [x] Observation contract: the real CLI builds a pack via the Ollama adapter on this machine, skip-if-down; the trace is asserted.
- [x] Sprint sweet spot: `cli.py` + `__main__.py` authored (registry inside `cli.py`), one concept; `packs`/`inspect` deferred to the next sprint.
