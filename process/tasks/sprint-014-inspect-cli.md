# Sprint 014 — `stylerag packs` and `stylerag inspect last`

---

```yaml
---
id: 014
status: closed
phase: 2
pass_kind: functional
---
```

---

## scope

Build the two read-only CLI commands the spec §8 names for v1 and the only built operators still missing: `stylerag packs` (list the built packs) and `stylerag inspect last` (print the last retrieve trace). Both tags are already locked in `signals/0.4.json` — `PACKS_LISTED(pack_count)` and `TRACE_READ(trace_path, found)`, `inspect`-category unframed single events. No new vocabulary, no change to ingest or retrieve. Done when `stylerag packs` lists each built pack's name, type, chunk count, and built_at and emits `PACKS_LISTED`, and `stylerag inspect last` prints the per-pack dense/keyword/fused/returned ids from `last_trace.json` (or says none has run) and emits `TRACE_READ` with the right `found`.

---

## prerequisites

- Sprints 0, 001–013; vocabulary v0.4 locked. Style shelved.

---

## context_files

- `sdd-kit-3/AGENTS.md` (read in full).
- `stylerag-spec.md` §2 (`stylerag packs` lists name, type, chunk count, built_at) and §5 (`inspect last` reads `last_trace.json`; if absent, "no retrieve has run yet and `inspect last` says so"). `stylerag-spec-round-2.md` §2 (same CLI surface).
- `signals/0.4.json` — `PACKS_LISTED(pack_count: int)` and `TRACE_READ(trace_path: string, found: bool)`, both `inspect` category, event stratum, unframed (the `sessions._comment` lists them as CLI one-shots); the `CLI` operator in `operators` emits `SOURCE_REGISTERED`, `PACKS_LISTED`, `TRACE_READ`.
- `stylerag/cli.py` — the existing `add`/`build`/`serve` subcommands, `_read_registry` (`registry.json` = `{name: {type, dir}}`), `REGISTRY_FILE`, `new_emitter`/`dump_jsonl`, the `--signals-out` pattern.
- `stylerag/build.py` (the `pack.json` it writes: `name`, `type`, `chunk_count`, `built_at` ISO-Z, `embedding`, `chunking`) and the pack-dir convention `packs/<name>.<type>/` (build writes `pack_path = packs/<name>.<type>/pack.db`; the server's `ServerState.pack_dir` resolves the same).
- `stylerag/retrieval.py` — the `last_trace.json` shape: `{query, packs: [{pack_name, dense:[{id,rank,distance}], keyword:[{id,rank,bm25}], fused:[{id,score}], returned:[ids]}]}`; the default `trace_path="last_trace.json"` (cwd).
- `tests/test_cli_e2e.py` — conventions for driving the CLI with `StubEmbedder`, capturing output and signals.
- `WORKING_AGREEMENT.md` (the `.venv`; the CLI canonical home) and `BLACKBOARD.md ## Decisions` (the `registry.json` cwd decision, the JSONL sink).

The builder may read more of the kit but need not.

---

## signal contract

### Emits (already in v0.4 — no new tags)

- `PACKS_LISTED(pack_count)` once per `stylerag packs`; `pack_count` is the number of built packs listed.
- `TRACE_READ(trace_path, found)` once per `stylerag inspect last`; `found` is whether `last_trace.json` existed.

### Invariants

- Both are unframed single events (no `build_run`/`server_session` around them).
- The vocabulary is not modified. `signals/0.1.json`…`0.4.json` unchanged.

---

## artifact contract

### Files modified

- `stylerag/cli.py`:
  - `packs` subcommand → `_cmd_packs`: read `registry.json`; for each registered name, resolve its pack dir `packs/<name>.<type>/` and read `pack.json` if present. Print one line per pack with name, type, chunk count, and built_at; a registered-but-unbuilt name (no `pack.json`) is shown as not built. Emit `PACKS_LISTED(pack_count=<built packs>)`. Empty registry prints a plain "no packs" line and `pack_count=0`.
  - `inspect` subcommand with a positional `what` (`choices=["last"]`) → `_cmd_inspect`: read `last_trace.json` (cwd, matching retrieve's default, overridable by an optional `--trace-path`). If absent, print that no retrieve has run yet and emit `TRACE_READ(trace_path, found=False)`. If present, print per pack the dense, keyword, fused, and returned ids (readably) and emit `TRACE_READ(trace_path, found=True)`.
  - Both accept `--signals-out PATH` like `build`/`serve`, writing the one-shot event to the JSONL sink when given.
- `tests/test_cli_e2e.py` — add the tests below.

### Content assertions

- `cli.py` registers `packs` and `inspect` subparsers; `inspect` takes `last`.
- `_cmd_packs` reads `pack.json` from `packs/<name>.<type>/`; `_cmd_inspect` reads `last_trace.json`.
- No new tag in any `signals/*.json` (file set and 33-tag count unchanged).

### Command exit codes

- `.venv/bin/python -m pytest tests/test_cli_e2e.py -v` returns 0.
- `.venv/bin/python -m pytest -k "not kleppmann and not real_ollama and not through_real"` returns 0.

---

## observation contract

### Deterministic (always runs; `StubEmbedder`, no network)

- `stylerag packs`: register two sources and build them with a `StubEmbedder`, then run `packs` with `--signals-out`. Assert the output names both packs with their type and a chunk count, and the sink shows `PACKS_LISTED(pack_count=2)`. A registered-but-unbuilt third name shows as not built and is excluded from `pack_count`. An empty registry gives `pack_count=0` and a "no packs" line.
- `stylerag inspect last`: with no `last_trace.json`, assert the output says no retrieve has run and the sink shows `TRACE_READ(found=False)`. Then run a `retrieve` (via `stylerag.retrieval.retrieve` with a `StubEmbedder`, writing `last_trace.json`), run `inspect last`, and assert the output prints the returned ids for the pack and the sink shows `TRACE_READ(found=True)`.

---

## done criteria

`stylerag packs` lists built packs with name/type/chunk-count/built_at and emits `PACKS_LISTED`; `stylerag inspect last` prints the last trace or says none ran and emits `TRACE_READ` with the right `found`; no new vocabulary; the suite passes. This completes the v1 CLI surface (`add`, `build`, `packs`, `inspect`, `serve`).

---

## notes

- Read-only commands. Neither builds, embeds, calls a model, or writes a pack; `inspect` only reads `last_trace.json`, `packs` only reads `registry.json` and each `pack.json`.
- `stdout` here is ordinary CLI output (unlike the server, where stdout is the protocol) — print the listing to stdout.
- Do not change `add`/`build`/`serve`, the retrieve path, or the trace format. One concept: the two introspection commands.

---

## self-review checklist

- [x] Scope is one concept: the two read-only CLI introspection commands.
- [x] `context_files` covers the two tags, the registry and pack.json shapes, the trace shape, and the CLI conventions.
- [x] Signal contract uses only existing v0.4 tags; both are unframed single events.
- [x] Artifact contract is gradable: the two subcommands, the reads, the no-new-tag check, both pytest exit codes.
- [x] Observation contract: `packs` lists built packs and counts them; `inspect last` handles both the absent and present trace with the right `found`.
- [x] Sprint sweet spot: `cli.py` plus its test; small, one concept, completes the v1 CLI.
