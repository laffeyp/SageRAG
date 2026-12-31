# Sprint 063 — PackStore

---

```yaml
---
id: 063
status: closed
phase: 6
pass_kind: functional
---
```

---

## scope

One class knows the tables of a pack.

Refactoring: Extract Class; Move Function.

---

## prerequisites

- 062

## context_files

- `sdd-kit-3/AGENTS.md`
- `process/planning/2026-12-30-restructure/SKELETON-2026-12-31-pass-3.md`
- `process/planning/2026-12-30-restructure/PLAN-2026-12-30-restructure.md`, sections 2 and 3
- `/Users/peterlaffey/Documents/Claude/Projects/Agent Orchestration/standards/python-form.md`, rules 11 to 21
- `sagerag/packs/store.py`, `sagerag/packs/schema.py`, `sagerag/packs/registry.py`, `sagerag/document.py`
- `sagerag/indexing/build.py`, `sagerag/retrieval/candidates.py`, `sagerag/retrieval/search.py`: read, not changed
- `tests/packs/`, `tests/indexing/test_big_build.py`

---

## what to do

1. Write `PackStore`, `StoredSource`, `IndexedSource` and `PackCounts` in `sagerag/packs/store.py`, as the skeleton has them. The SQL is that of the private functions now in that file, of `_keyword` in `sagerag/retrieval/candidates.py`, and of the statements inside `build_pack` in `sagerag/indexing/build.py`. Move it; do not invent.
2. `documents`, `open_page` and `remove_source` use `PackStore`.
3. Write `tests/packs/test_store.py`: save and read back; `save(replaces=...)` leaves one copy and a keyword index that passes FTS5's own `integrity-check`; `remove`; `finish`; `nearest`, `matching` and `passages`; a pack whose `chunks` table has neither `title` nor `part` is searched; `open` on a pack without the index leaves the file as it was; an error inside `save` leaves nothing of that source.
4. Leave the private functions `_dense`, `_fetch`, `_new_pack`, `_save_source`, `_unindex`, `_delete_source_rows` and `_unfinished_sources` where they are, because `build.py` and `search.py` still call them. Where the class needs the same SQL, write the method once and let the old function call it. They go in sprints 065 and 066.

## what must stay so

- `_unindex` comes before the rows are deleted, or the keyword index is wrong. `remove_source` serves packs of old schemas whose keyword index has no `title`, so it rebuilds the index instead; keep that.
- `save` is all or nothing.
- `Page.text` for a page without words is "(no text on this page)" or "(no text on this part)".

---

## signal contract

### Emits

- no new tag

### Invariants

- The signals of a build and of a search keep their fields, number and order.

---

## artifact contract

### Files created / modified

- `sagerag/packs/store.py`, `sagerag/packs/__init__.py`, `tests/packs/test_store.py`

### Content assertions

- `class PackStore` has every method of the skeleton.
- `scripts/raw_strings.py` prints nothing.

### Command exit codes

Run from the root of the working copy, with `PYTHONPATH=$PWD`:

- `/Users/peterlaffey/sagerag/.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0
- `/Users/peterlaffey/sagerag/.venv/bin/lint-imports` returns 0
- `/Users/peterlaffey/sagerag/.venv/bin/ruff check --config ruff-form.toml` and `mypy --strict --ignore-missing-imports` find nothing in the files listed above, other than `PLC0415` for the heavy libraries

---

## observation contract

- Kept by the supervisor after merging: `scripts/saved_outputs.py compare`, the real-pack tests and the whole-book tests.

---

## done criteria

The signatures are those of the skeleton and every check above passes.

---

## outcome (closed 2026-12-31)

`PackStore` holds the SQL of a pack; twelve new tests, one of them on a pack of the layout before titles and parts. `_unindex` and `_delete_source_rows` are still functions that the class calls; their bodies go into it in sprint 066, with the other private functions.

Rubber Duck Pass: `SOURCE_REMOVED` as before.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: one concept, its test, and the call sites it breaks.
