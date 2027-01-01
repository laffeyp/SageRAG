# Sprint 071 — A pack keeps only the pictures it points to

---

```yaml
---
id: 071
status: closed
phase: 6
pass_kind: functional
---
```

---

## scope

A build gives each picture a new number and a new file. When a document is built again, or a build is stopped and started again, the files written before stay on disk and nothing points to them. Four packs hold 3,936 such files, 412 MB.

Done when a finished build, and `sagerag remove`, leave in the pack's `figures/` only the pictures its databases point to.

---

## prerequisites

- 070

## context_files

- `sdd-kit-3/AGENTS.md`
- `sagerag/indexing/build.py`, `sagerag/indexing/figures.py`
- `sagerag/packs/store.py`, `sagerag/packs/registry.py`, `sagerag/packs/schema.py`
- `tests/indexing/test_big_build.py`, `tests/indexing/test_incremental_build.py`, `tests/packs/test_remove.py`, `tests/support/`

---

## what to do

1. `PackStore` gets a method that gives the `image_path` of every figure the pack holds.
2. One function in `sagerag/packs/` takes a pack's folder and deletes the stray pictures. A picture is stray when its file is in `figures/`, is named `<number>.png`, and no database of the pack points to it. The databases are `pack.db`, the one a rebuild keeps (`pack.previous.db`) and an unfinished one (`pack.building.db`), each if it is there.
3. If any database that is there cannot be read, nothing is deleted.
4. `_Build.run` calls it as its last step on success, after `pack.json` is written. `remove_source` calls it after the document's rows are gone.
5. `pack.previous.db` and `pack.building.db` get their names from one place. Look at how `_put_in_place` makes the first of them.
6. Tests, with a stub extractor that gives figures: a document built again leaves no stray; a stopped build leaves none once the next one finishes; a full rebuild keeps the pictures of `pack.previous.db`, and the rebuild after it clears them; `remove` clears those of its document and no other; an unreadable database means nothing is deleted; a file of any other name in `figures/` is left.

## what must stay so

- No file outside the pack's own `figures/` is touched, and no source file, ever.
- Numbering goes on past the highest picture there is.
- A failed or stopped build deletes nothing.

---

## signal contract

### Emits

- no new tag

### Invariants

- The signals of a build and of a removal keep their fields, number and order.

---

## artifact contract

### Files created / modified

- `sagerag/packs/`, `sagerag/indexing/build.py`, `tests/indexing/`, `tests/packs/`

### Content assertions

- SQL is in `sagerag/packs/store.py` and `schema.py` only.

### Command exit codes

Run from the root of the working copy, with `PYTHONPATH=$PWD`:

- `/Users/peterlaffey/sagerag/.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0
- `/Users/peterlaffey/sagerag/.venv/bin/lint-imports` returns 0
- `/Users/peterlaffey/sagerag/.venv/bin/ruff check sagerag` and `/Users/peterlaffey/sagerag/.venv/bin/mypy sagerag` return 0
- `scripts/raw_strings.py` reports 0

---

## observation contract

- Kept by the supervisor after merging: each pack on disk is built again with nothing changed, and its picture files are counted against its rows.

---

## done criteria

The six tests pass and every check above passes.

---

## outcome (closed 2027-01-01)

A finished build deletes the numbered pictures in its pack's `figures/` that none of the pack's databases points to. When a database cannot be read, or there is no `pack.db`, or `figures/` is a link, every file stays.

**The card was wrong in one place.** It had `sagerag remove` clear the pictures as well. A build writes a document's pictures before it saves the rows that point to them, so a removal at that moment would have deleted them. The builder saw it and said so. A removal now deletes no picture; the next finished build does.

All six packs were built again with nothing changed. 3,936 files went, 412 MB, and in each pack the files left are exactly those its rows name.

Two builds of one pack at the same time were never safe, and are not now.

Rubber Duck Pass: no signal says that pictures were deleted. The vocabulary has no tag for it, and the files are the pack's own.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: one concept, its test, and the call sites it breaks.
