# Sprint 018 — build syncs a pack to its documents

---

```yaml
---
id: 018
status: closed
phase: 3
pass_kind: functional
---
```

---

## scope

Make `build` sync a pack to the documents in its source directory instead of re-ingesting every file every run. On a build, each source file is in one of three states, decided by a content hash against what the pack already holds: unchanged (skip — no extract, no embed), new or changed (extract, chunk, embed, write its rows), or gone (its chunks and vectors are deleted). So adding one book to the ten-book pack embeds one book; changing one re-embeds one; deleting one drops its chunks. This is the one operation behind the three things a user does to a pack — add a document, change a document, remove a document — each of them "edit the folder, build."

Mechanism: `sources.rel_path` gains `UNIQUE`; `build_pack` opens an existing compatible `pack.db` and updates it in place rather than unlinking it; a `meta` table records the schema and embedding model so a build knows the db is reusable; unchanged sources keep their stored chunks and vectors untouched; a changed or removed source has its own rows deleted from `chunks`, `vec_chunks`, and `figures` (the FTS index is rebuilt from the current `chunks` after the deletes and inserts). A build whose embedder or vector dim differs from the pack's recorded model rebuilds fresh (vectors from two models cannot mix). The new tag `SOURCE_REMOVED` and a `sources_removed` field on `BUILD_COMPLETE` trace a drop (vocabulary v0.5).

Done, by a logical check with a `StubEmbedder` (not a byte check — SQLite rewrites page order on any write): a second build with no file change embeds zero chunks and reports every source unchanged; changing one file re-embeds only that file's chunks and leaves the others' rows unchanged; adding one file embeds only its chunks; deleting one file from the directory drops exactly that source's `chunks` and `vec_chunks` rows and emits `SOURCE_REMOVED`, with the other sources intact.

---

## prerequisites

- 015 (git), 016 (corpus manifest), 017 (served reranker). Independent of 017.
- `signals/0.4.json` is the live vocabulary; this sprint evolves it to v0.5 (adds `SOURCE_REMOVED`, adds `BUILD_COMPLETE.sources_removed`).

---

## context_files

- `sdd-kit-3/AGENTS.md`; `grammar/PRINCIPLES.md` (the proposal taxonomy — `NEW_TAG_PROPOSED`, `PAYLOAD_FIELD_PROPOSED`).
- `stylerag-productionization-design.md` §1.2 (incremental ingest: content-hash ledger, replace-on-change, delete-on-remove; never re-embed the unchanged) and §3 step for the merged add/change/remove operation.
- `stylerag/build.py` (full) — `build_pack`, the extract pool, the per-source loop, the embed loop, the db write, and the 2026-12-04 (sprint 004) Decision that a fresh build may unlink `pack.db` (its revisit condition is this sprint).
- `stylerag/schema.py` — `create_schema` (add `UNIQUE` on `sources.rel_path`; the `meta` table already exists and is unwritten).
- `signals/0.4.json` — `SOURCE_UNCHANGED(rel_path, content_hash)` already exists; `BUILD_COMPLETE(sources_built, sources_unchanged, sources_skipped, chunk_count, elapsed_seconds, exit_code)`; the state-transition rules for `SOURCE_READ`/`SOURCE_UNCHANGED`/`SOURCE_CHUNKED`/`SOURCE_SKIPPED`.
- `BLACKBOARD.md ## Decisions` — the 2026-12-09 resequence (this is new 018).
- `tests/test_build_e2e.py` — the `StubEmbedder` build harness and signal assertions this sprint extends.

---

## signal contract

### Emits

- `SOURCE_UNCHANGED` (`rel_path`, `content_hash`) — per source whose hash matches the pack's; no re-embed (already in the vocabulary, never yet emitted).
- `SOURCE_REMOVED` (`rel_path`) — per source in the pack whose file is no longer in the directory; its rows are deleted. **New in v0.5.**
- `BUILD_COMPLETE` gains `sources_removed` (int). **New field in v0.5.**
- The existing `SOURCE_READ` → `SOURCE_EXTRACTED` → `SOURCE_CHUNKED` and `EMBED_BATCH_*` fire only for new or changed sources.

### Invariants

- A hash-unchanged file emits `SOURCE_UNCHANGED` only, not `SOURCE_READ` (the locked rule; `SOURCE_UNCHANGED` subsumes its read).
- Within one build a source path reaches exactly one of `SOURCE_CHUNKED`, `SOURCE_UNCHANGED`, `SOURCE_SKIPPED`, or `SOURCE_REMOVED`.
- `EMBED_BATCH_REQUESTED` counts only new-or-changed sources' chunks; zero on a no-change build.
- v0.5 is a supervised evolution: `signals/0.5.json` adds the tag and the field, keeps every v0.4 element, parses, and is recorded in `signals/0.5-rationale.md` and `signals/proposals.json`. v0.1–v0.4 stay on disk.

---

## artifact contract

### Files created

- `signals/0.5.json`, `signals/0.5-rationale.md`.
- `tests/test_incremental_build.py`.

### Files modified

- `stylerag/schema.py` — `UNIQUE` on `sources.rel_path`.
- `stylerag/build.py` — incremental sync: hash all files first; partition into unchanged / new-or-changed / removed; extract and embed only new-or-changed; open and update an existing compatible `pack.db` in place (delete changed/removed sources' `chunks`/`vec_chunks`/`figures` rows, insert new/changed, leave unchanged); rebuild FTS from `chunks`; write `meta`; emit `SOURCE_UNCHANGED`/`SOURCE_REMOVED` and the real `sources_unchanged`/`sources_removed`. Set `VOCAB_VERSION = "0.5"`.
- `stylerag/signals.py` — default vocabulary path → `signals/0.5.json`.
- `signals/proposals.json` — record the two ratified proposals.

### Content assertions

- `schema.py`: `CREATE TABLE sources` includes `UNIQUE` on `rel_path`.
- `signals/0.5.json`: parses; contains `SOURCE_REMOVED`; `BUILD_COMPLETE.payload` includes `sources_removed`; every v0.4 tag still present.
- `build.py`: `VOCAB_VERSION == "0.5"`; no `pack_path.unlink()` on the in-place path; emits `SOURCE_REMOVED`.
- `signals.py`: default path is `signals/0.5.json`.

### Command exit codes

- `.venv/bin/python -m pytest tests/test_incremental_build.py -q` returns 0.
- `.venv/bin/python -m pytest -k "not kleppmann and not real_ollama and not through_real"` returns 0.

---

## observation contract

### Deterministic (always runs; `StubEmbedder`, no network)

Build a pack from two text files, then drive the four operations against the same pack directory and rebuild each time, asserting on the signal trace and the rows:

- **No change:** second build emits `SOURCE_UNCHANGED` for both files, no `SOURCE_READ`/`EMBED_BATCH_REQUESTED`, `BUILD_COMPLETE(sources_built=0, sources_unchanged=2, sources_removed=0)`; the `chunks` rows are identical to before (same ids, text, vectors).
- **Change one file:** rewrite file b; rebuild emits `SOURCE_UNCHANGED` for a and `SOURCE_READ`→`SOURCE_EXTRACTED`→`SOURCE_CHUNKED` for b; `EMBED_BATCH_REQUESTED` counts only b's chunks; a's chunk ids and vectors are unchanged.
- **Add one file:** add file c; rebuild embeds only c's chunks; a and b unchanged.
- **Remove one file:** delete file b from the directory; rebuild emits `SOURCE_REMOVED(rel_path=b)`, deletes exactly b's `chunks` and `vec_chunks` rows, `BUILD_COMPLETE(sources_removed=1)`, embeds zero; a and c intact and retrievable.

### Real (gated, `through_real`; excluded from the fast run)

- Against a real Qwen3 pack, a no-change rebuild embeds zero and the pack still retrieves; adding one small document embeds only that document (confirmed by `EMBED_BATCH_REQUESTED` counts in the trace).

---

## done criteria

A build syncs the pack to its directory: unchanged documents are skipped with no re-embed, a changed document re-embeds only itself, a new one embeds only itself, a removed one has its chunks and vectors deleted and emits `SOURCE_REMOVED`. A no-change rebuild embeds zero. Vocabulary evolves to v0.5 under the proposal taxonomy. The fast suite passes.

---

## notes

- FTS maintenance: rather than per-row `fts_chunks` delete ordering, the build rebuilds the external-content FTS index from the current `chunks` table after all deletes and inserts (`INSERT INTO fts_chunks(fts_chunks) VALUES('rebuild')`). `vec_chunks` is a `vec0` virtual table with no rebuild, so its rows are deleted and inserted explicitly per changed/removed source. This is the simplest correct per-source delete; recorded as a decision at close.
- Compatibility guard: a build reuses an existing `pack.db` only when `pack.json`'s embedding model and dim match the current embedder and the db carries the v0.5 `meta` schema marker. Otherwise it rebuilds fresh (the sprint-004 unlink path stays for that case). Vectors from two models must never mix.
- Orphaned figure images from a changed or removed source are left on disk under the git-ignored `packs/`; figure numbering for new images continues past the highest existing number so it never overwrites a kept figure.
- The `stylerag remove <pack> <doc>` convenience verb (delete the file from the directory, then this build drops it) is a thin follow-on; the operation "remove a document" is already delivered here by deleting the file and building. Not in this sprint's two code files (hard rule 6).

---

## self-review checklist

- [x] Scope is one concept: a build syncs the pack to its documents (add/change/remove as the three cases).
- [x] `context_files` covers the build pipeline, the schema, the vocabulary and its transition rules, and the proposal taxonomy.
- [x] Signal contract: `SOURCE_UNCHANGED` (existing) + `SOURCE_REMOVED` and `sources_removed` (v0.5, ratified via the taxonomy); the unchanged-emits-only-`SOURCE_UNCHANGED` rule honored.
- [x] Artifact contract is gradable: the schema constraint, the v0.5 parse + tag + field, the `VOCAB_VERSION`, the no-unlink in-place path, both pytest exit codes.
- [x] Observation contract present (`pass_kind: functional`): the four operations asserted on signals and rows with a stub, plus a gated real no-change/add check.
- [x] Sprint sweet spot: `build.py` + `schema.py` (plus the vocabulary evolution, a founding-style change, and its test); one concept. The `remove` CLI verb is deferred.
