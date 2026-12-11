# Sprint 028 — document-grain CLI: remove and add

---

```yaml
---
id: 028
status: closed
phase: 3
pass_kind: functional
---
```

---

## scope

Give the CLI the verb the product's own promise requires. The design says a document "remains in that pack until the user explicitly removes it" (round-2 1.1, design 1.5), but `stylerag` has `add`, `build`, `packs`, `fetch`, `inspect`, `serve` and no `remove`. Removal works today only as a side effect of `build` syncing to the source directory; the named command does not exist.

Add `stylerag remove <pack> <doc>`: it drops one document from a pack, triggering the per-source delete already built in sprint 018 (its `chunks`, `vec_chunks`, and `fts_chunks` rows, and its `sources` row), and emits `SOURCE_REMOVED`. Move `add` to document grain so the unit a user adds is the unit a user removes — `add` registers a document (or a directory as a set of documents), not only a bare directory.

One concept: the user adds and removes at the grain of a document. Files: `stylerag/cli.py` and the build/remove path it calls.

Done when a document is removed by command, a test shows its chunk and vector rows gone and the other documents' rows untouched, and `add` registers at document grain.

---

## prerequisites

- 018 (the per-source delete and `SOURCE_REMOVED` exist). 021 (a pack to remove from).

## context_files

- `stylerag-productionization-plan.md` stage 4, sprint 028.
- `stylerag/cli.py` — the subparser block; `registry.json` shape (`name -> {type, dir}`).
- `stylerag/build.py` — the per-source delete and `SOURCE_REMOVED` emit (sprint 018), the path `remove` reuses.
- `signals/0.5.json` — `SOURCE_REMOVED` already exists (v0.5); no vocabulary change.

---

## signal contract

### Emits

- `SOURCE_REMOVED(rel_path)` — already in v0.5; `remove` fires it for the dropped document. No new tag.

### Invariants

- No `signals/*.json` change. Removing one document leaves every other document's `chunks` and `vec_chunks` rows byte-for-byte unchanged (compare rows, not the file).

---

## artifact contract

### Files created / modified

- `stylerag/cli.py` — a `remove` subparser (`stylerag remove <pack> <doc>`) that calls the per-source delete; `add` extended to document grain.
- `tests/test_cli_e2e.py` — the remove path and the document-grain add.

### Content assertions

- `stylerag remove` is a registered subcommand; its handler deletes the named document's rows from `chunks`, `vec_chunks`, `fts_chunks`, and `sources`.
- After removing one document, the other documents' chunk count and vector count are unchanged and a keyword search still returns their rows.
- `add` accepts a single document path and records it at document grain.

### Command exit codes

- `.venv/bin/python -m pytest tests/test_cli_e2e.py -q` returns 0.
- `.venv/bin/python -m stylerag remove <pack> <doc>` returns 0 on a built pack and non-zero on an unknown pack or document.

---

## observation contract

### Deterministic (always runs; stub embedder, no network)

- Build a two-document stub pack; `stylerag remove` one document; assert its `chunks`/`vec_chunks`/`fts_chunks` rows are gone, the other document's rows are intact, `SOURCE_REMOVED` fired once, and a keyword search over the removed document returns nothing while the kept document still answers.
- `remove` on an unknown document exits non-zero and changes no rows.

---

## done criteria

A `remove` command that drops one document and its rows, leaving the rest intact and traced by `SOURCE_REMOVED`; `add` at document grain; the CLI tests green.

---

## outcome (closed 2026-12-10)

`remove_source(pack_path, rel_path, emit)` added to `build.py`, reusing the sprint-018 `_delete_source_rows`: it deletes the document's chunk, vector, figure, and source rows, rebuilds the FTS index from what remains, updates the `pack.json` counts, and emits `SOURCE_REMOVED`. `stylerag remove <pack> <doc>` wraps it in `cli.py` and also drops the file from the pack's folder so a later build does not resurrect it (the build syncs to the folder, sprint 018). `add` gained document grain: a file argument is copied into `corpora/<name>/` and the pack is registered there, so the unit added is the unit removed.

Tests (`tests/test_remove.py`, deterministic stub pack): removing a.md drops exactly its chunks and vectors, leaves b.md's rows untouched, rebuilds the FTS so a.md's distinctive word no longer matches while b.md's still does, drops the file from the folder, and emits `SOURCE_REMOVED`; an unknown document returns 1 and changes nothing; `add` with a file copies it into the pack folder. Fast suite 132 green; `stylerag --help` lists `remove`.

Decision (resolve-and-record): `remove` deletes both the pack.db rows and the document's file in the pack folder, because sprint 018 makes the folder the pack's membership — leaving the file would let the next build re-add it, defeating "remains until explicitly removed" (design 1.1). Revisit if a keep-the-file, exclude-from-pack semantics is wanted (that needs a removed-ledger).

## notes

- The delete mechanism is sprint 018's; this sprint is the CLI surface over it, so the risk is argument handling and the FTS rebuild order, both covered by the deterministic test.
- Removing the last document in a pack leaves an empty pack, not a deleted one (no-deletions and persistence); the test covers the second-to-last removal, and the empty-pack case is recorded if it needs its own handling.

---

## self-review checklist

- [x] Scope is one concept: add and remove at document grain.
- [x] `context_files` covers the CLI, the delete path, and the existing `SOURCE_REMOVED` tag.
- [x] Signal contract: reuses `SOURCE_REMOVED`; no new tag.
- [x] Artifact contract gradable: the subcommand, the row deletions, the untouched-rest assertion, two exit codes.
- [x] Observation contract present: a deterministic remove-and-check on a stub pack.
- [x] Sprint sweet spot: the CLI surface over an existing delete; one concept.
