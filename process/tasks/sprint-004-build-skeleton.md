# Sprint 004 — build pipeline (walking skeleton, first end-to-end signal trace)

---

```yaml
---
id: 004
status: closed
phase: 1
pass_kind: functional
---
```

---

## scope

Author `stylerag/build.py`, the build pipeline (per `WORKING_AGREEMENT.md` canonical home registry). It exposes `build_pack(*, pack_name, pack_type, source_dir, pack_path, emit, embed, model="nomic-embed-text") -> int` that builds one knowledge or style pack end to end and returns the exit code. It walks `source_dir` in sorted order, reads and sha256-hashes each file, skips a binary (null byte in the first 1024 bytes) or UTF-8-decode-failing file, chunks the rest with `stylerag.chunking.chunk_document` (`target_tokens=800` knowledge, `300` style), embeds every chunk through the injected `embed` callable in batches of 64, writes `sources`/`chunks`/`vec_chunks`/`fts_chunks` into a real `pack.db` via `stylerag.schema`, populates the FTS index, writes `pack.json` (spec §1), and emits the full build-run signal trace through the injected `emit` — `BUILD_STARTED`, per file one of `SOURCE_READ`→`SOURCE_CHUNKED` or `SOURCE_SKIPPED`, `EMBED_BATCH_REQUESTED`/`EMBED_BATCH_RETURNED` (or `EMBED_FAILED`), `PACK_WRITTEN`, `BUILD_COMPLETE`. The embedder and the emitter are injected, so the test drives the real pipeline with a deterministic stub embedder and no Ollama. This is the project's first end-to-end run: done when `tests/test_build_e2e.py` builds a two-file fixture pack, captures the emitted trace, dumps it to JSONL, and asserts both the trace (against `signals/0.1.json`'s invariants, via `assert_signal`) and the artifacts (`pack.db` rows and `pack.json` counts).

---

## prerequisites

- Sprints 0, 001 (schema), 002 (signal spine), 003 (chunker).

---

## context_files

- `sdd-kit-3/AGENTS.md` (read in full).
- `stylerag-spec.md` §1 (the `pack.json` fields and the `pack.db` tables), §2 (the per-file build pipeline steps and exit codes), §3 (chunk sizes), §4 (embedding — the batch of 64, dim 768).
- `signals/0.1.json` (the build-run tags and their payloads; the `build_run` session strata; the temporal/transition invariants this trace must satisfy).
- `stylerag/schema.py` (`connect`, `create_schema`), `stylerag/chunking.py` (`chunk_document`, `Chunk`), `stylerag/signals.py` (`new_emitter`, `dump_jsonl`, `assert_signal`, `assert_no_signal`).
- `WORKING_AGREEMENT.md` (the `.venv` interpreter; the Observation and end-to-end test harness section; the stub-embedder decision; strict extras).
- `BLACKBOARD.md ## Decisions` (the signal-sink, stub-embedder, and `N.INT` decisions; the `SOURCE_CHUNKED`-emitted-by-the-pipeline decision).
- `sdd-kit-3/example/src/wordcount/scanner.py` and `.../__main__.py` (the pattern for a signal-emitting pipeline and a JSONL sink).

The builder may read more of the kit but need not.

---

## signal contract

### Emits

- `BUILD_STARTED` (`pack_name`, `pack_type`, `vocab_version`)
- `SOURCE_READ` (`rel_path`, `content_hash`, `byte_count`) — per new file
- `SOURCE_SKIPPED` (`rel_path`, `reason`) — per binary/decode file; `reason` ∈ `{binary_detected, decode_error}`
- `SOURCE_CHUNKED` (`rel_path`, `chunk_count`) — per chunked file
- `EMBED_BATCH_REQUESTED` (`batch_size`, `model`), `EMBED_BATCH_RETURNED` (`batch_size`, `dim`), `EMBED_FAILED` (`reason`, `model`) — around the injected embed calls
- `PACK_WRITTEN` (`source_count`, `chunk_count`)
- `BUILD_COMPLETE` (`pack_name`→ no; `sources_built`, `sources_unchanged`, `sources_skipped`, `chunk_count`, `elapsed_seconds`, `exit_code`)

All tags are emitted through the injected `emit` (the project's strict emitter from `stylerag.signals`). The pipeline emits the embed-batch tags around the injected embedder; the embedder is transport (consistent with the `SOURCE_CHUNKED`-by-the-pipeline decision). `SOURCE_UNCHANGED` is NOT emitted in this sprint — a fresh build has no unchanged files; incremental rebuild (the hash-skip path, `sources_unchanged`) is a later sprint, and `sources_unchanged` is reported as 0.

### Consumes

- `stylerag.schema`, `stylerag.chunking`, `stylerag.signals`; `signals/0.1.json` via the emitter.

### Invariants

- Every emitted tag is in `signals/0.1.json` and carries its required payload (the strict emitter enforces this).
- `BUILD_STARTED` is the first build-run tag; `BUILD_COMPLETE` is the last and fires exactly once; `sources_built + sources_unchanged + sources_skipped` equals the file count.
- Each `rel_path` reaches exactly one of `SOURCE_CHUNKED` or `SOURCE_SKIPPED` (per-file exclusivity; no `SOURCE_UNCHANGED` this sprint).
- `vec_chunks` gets one 768-dim vector per chunk; `fts_chunks` is populated from `chunks`.
- `signals/0.1.json` is not modified.

---

## artifact contract

### Files created

- `stylerag/build.py`
- `tests/test_build_e2e.py`
- `tests/fixtures/knowledge/` — at least three files: two readable `.md`/`.txt` with headings and enough text for several chunks, and one binary file (a null byte in the first 1024 bytes) to exercise `SOURCE_SKIPPED`.

### Files modified

- None.

### Content assertions

- `stylerag/build.py` defines `def build_pack(*, pack_name, pack_type, source_dir, pack_path, emit, embed, model="nomic-embed-text") -> int`.
- `build_pack` returns `0` when nothing is skipped, `2` when a file is skipped, `1` on an unrecoverable error (embed failure or a missing source dir).
- `build_pack` writes `pack.json` next to `pack.db` with the spec §1 fields (`name`, `type`, `embedding{provider,model,dim}`, `chunking{strategy,target_tokens,overlap}`, `retrieval{dense_k,keyword_k,rrf_k,top_m}`, `built_at`, `source_count`, `chunk_count`).
- `tests/test_build_e2e.py` builds the fixture pack with a deterministic stub embedder (fixed 768-dim vectors), not Ollama.

### Command exit codes

- `.venv/bin/python -m pytest tests/test_build_e2e.py -v` returns 0.
- `.venv/bin/python -m pytest` returns 0 (sprints 001–003 still pass).

---

## observation contract

This is the walking-skeleton integration sprint (technique #16); the observation contract is the point of the sprint.

### Input fixtures

- `tests/fixtures/knowledge/` (two readable text files + one binary).
- A deterministic stub embedder: `stub_embed(texts) -> [[float]*768 for _ in texts]`, vectors a fixed function of the text (e.g. a seeded hash), defined in the test. Gated out of production by being test-only (it is passed in; `build_pack` never defaults to it).

### Driving steps

- Construct a fresh emitter (`stylerag.signals.new_emitter()`), call `build_pack(pack_name="demo", pack_type="knowledge", source_dir=<fixtures>, pack_path=<tmp>/demo.knowledge/pack.db, emit=emitter.emit, embed=stub_embed)`, then `dump_jsonl(emitter, <tmp>/trace.jsonl)`.

### Expected captured trace (asserted with assert_signal over the emitter, and re-read from the JSONL)

- `assert_signal(em, "BUILD_STARTED", pack_type="knowledge")`.
- `SOURCE_READ` fires for each of the two readable files; `SOURCE_CHUNKED` fires for each with `chunk_count >= 1`.
- `SOURCE_SKIPPED` fires once with `reason="binary_detected"` for the binary file.
- `EMBED_BATCH_REQUESTED` and `EMBED_BATCH_RETURNED` each fire at least once with `dim=768`.
- `assert_signal(em, "PACK_WRITTEN")` and `assert_signal(em, "BUILD_COMPLETE", exit_code=2)` (one file was skipped).
- Trace invariants: the first build-category signal is `BUILD_STARTED`; `BUILD_COMPLETE` appears exactly once and last; `sources_built + sources_unchanged + sources_skipped == 3`; `assert_no_signal(em, "SOURCE_UNCHANGED")`; no tag outside `signals/0.1.json` (the strict emitter guarantees this, but assert the trace tags are a subset of the vocabulary).

### Expected artifacts

- `pack.db` exists; `chunks` row count equals the summed `chunk_count`; `vec_chunks` row count equals the `chunks` count; an FTS5 `MATCH` for a word present in a fixture returns that chunk.
- `pack.json` parses and its `chunk_count` and `source_count` match the trace's `BUILD_COMPLETE`/`PACK_WRITTEN`.

### Optional integration check

- If a `.venv` import of a real Ollama client is trivial and Ollama is reachable, a test marked as integration may build with the real embedder; otherwise skip it. The deterministic stub build is the required gate; the real-model build is not required to pass in CI.

---

## done criteria

A real `build_pack` run over the fixture corpus, driven by the test with a stub embedder, emits the full `BUILD_STARTED`→`BUILD_COMPLETE` trace through the strict emitter; the trace is captured, dumped to JSONL, and asserted against `signals/0.1.json`'s invariants; the `pack.db` and `pack.json` artifacts exist with counts matching the trace; a binary fixture yields `SOURCE_SKIPPED` and exit code 2. This is the project's first end-to-end SDD test.

---

## notes

- Embedder injection: `embed: Callable[[list[str]], list[list[float]]]`. The real Ollama client (next sprint, `stylerag/embedding.py`) will match this signature so `build_pack` takes it unchanged; keep `build_pack` ignorant of how `embed` gets its vectors.
- The pipeline emits the embed-batch tags (`EMBED_BATCH_*`) around the injected `embed` call and `SOURCE_CHUNKED` after calling the chunker — the build-run trace is owned by `build.py`, consistent with the sprint-003 decision. On an `embed` exception, emit `EMBED_FAILED` and return exit 1.
- `pack_path` is the `pack.db` path inside a `packs/<name>.<type>/` directory; `build_pack` creates the directory. `pack.json` sits beside `pack.db`.
- Vectors: encode with `sqlite_vec.serialize_float32` (the sprint-001 bridge mapping) when inserting into `vec_chunks` at each chunk's id.
- Do not author the real Ollama client, the CLI, `stylerag add`, the retrieval path, or the server here. One concept: the build pipeline skeleton and its end-to-end trace (hard rule 6). `build.py` is the one authored module; the test and fixtures are its proof.
- `SOURCE_UNCHANGED` / incremental rebuild is explicitly deferred to a later build sprint; record it in the Signal Report.

---

## self-review checklist

- [x] Scope is concrete and bounded: one authored module (`build.py`) plus its end-to-end test and fixtures; one concept (build a pack, emit the trace).
- [x] `context_files` covers the three modules it integrates, the spec sections, and the locked vocabulary's invariants.
- [x] Signal contract's `Emits` lists only real `signals/0.1.json` tags with their payloads; `SOURCE_UNCHANGED` deferral is stated.
- [x] Artifact contract is gradable: `build_pack` signature and exit codes, `pack.json` fields, the stub-embedder build; commands run under `.venv`.
- [x] Observation contract is the sprint's core: a captured trace asserted against the vocabulary, plus the `pack.db`/`pack.json` witnesses — the first real end-to-end test.
- [x] Sprint sweet spot: one authored module; the integration reaches across schema/chunker/spine by design (a walking skeleton), which is the point of the sprint.
