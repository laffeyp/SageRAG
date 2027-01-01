# Sprint 066 — A build in steps

---

```yaml
---
id: 066
status: closed
phase: 6
pass_kind: functional
---
```

---

## scope

`build_pack` takes `BuildSettings` and `BuildTools`, and a build reads as the list of its steps.

Refactoring: Introduce Parameter Object; Extract Class; Extract Function.

---

## prerequisites

- 064, 065

## context_files

- `sdd-kit-3/AGENTS.md`
- `process/planning/2026-12-30-restructure/SKELETON-2026-12-31-pass-3.md`
- `process/planning/2026-12-30-restructure/PLAN-2026-12-30-restructure.md`, sections 2 and 3
- `/Users/peterlaffey/Documents/Claude/Projects/Agent Orchestration/standards/python-form.md`, rules 11 to 21
- `sagerag/indexing/`, `sagerag/packs/store.py`, `sagerag/packs/registry.py`, `sagerag/ingestion/passages.py`
- `sagerag/cli/commands.py`: `_cmd_build`
- `tests/indexing/`, `tests/packs/test_remove.py`, `tests/packs/test_pages.py`, `tests/support/small_packs.py`

---

## what to do

1. Write `BuildSettings` and `BuildTools` in `sagerag/indexing/build.py` and give `build_pack` the signature of the skeleton.
2. Write the private class `_Build`. It holds what a build knows: the settings and tools, the store once there is one, the counts, the last figure number. Its `run` is the list of the steps, each a method with a name: look at what is there, sort the files into those to read and those unchanged, take out what is left out, read, divide, embed, save, finish, put the new pack in the old one's place, write `pack.json`.
3. Use `PackStore` for everything that touches a database. Remove `_new_pack`, `_save_source` and `_unfinished_sources` from `packs/store.py`; nothing else calls them. The bodies of `_unindex` and `_delete_source_rows` become private methods of `PackStore`.
4. `_handle_figures` in `figures.py` gets at most 6 parameters. The names other modules import lose their leading underscore, in `figures.py` and `workers.py`.
5. Change every caller: `_cmd_build`, the tests, and `eval/style_trial.py`.

## what must stay so

- One document in memory at a time; at most twice as many files in hand as there are workers.
- Each document saved in one transaction. A build stopped by an error at embedding leaves `pack.building.db`, returns 1, and the next build with the same settings goes on from it.
- The old pack is whole until the new one is. It is then kept as `pack.previous.db` and `pack.previous.json`.
- The worker pool is closed, and its workers ended, when a build stops early: `outcomes.close()`.
- A document without passages that comes before the first vector is kept back and saved at the end, because the first vector sets the dimension.
- A changed document's old rows go in the same transaction as its new ones; one that cannot be read keeps its old rows.
- What makes a pack be updated in place and not built again: model, schema, profile, captions, structure, tokenizer.
- The signals, in order, with `sources_built + sources_unchanged + sources_skipped` equal to the files with an outcome.
- The catch of every error around an injected extractor, captioner and embedder; each keeps its reason beside it.

---

## signal contract

### Emits

- no new tag

### Invariants

- The signals of a build and of a search keep their fields, number and order.

---

## artifact contract

### Files created / modified

- `sagerag/indexing/`, `sagerag/packs/store.py`, `sagerag/cli/commands.py`, the tests and `eval/style_trial.py` where they call `build_pack`

### Content assertions

- No function in `sagerag/indexing/` is over 60 lines or has more than 6 parameters.
- No SQL and no `connect` in `sagerag/indexing/`.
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

`build_pack` was one function of about 290 lines with 13 parameters. It is a class whose `run` is a list of ten steps, and takes 6. `indexing/` holds no SQL. The builder ran 47 builds on made-up files with the old code and the new; signals, rows, scores and files were the same.

A build stopped under the old code goes on under the new: the record of what it was built with is byte for byte the same.

Two things differ. A document left out of a pack by the registry is taken out with a rebuild of the whole keyword index, which is slower on a large pack; `sagerag remove` has already taken it out in the usual case. And a fault that was there before is mended in a commit of its own: a folder in which no document has any text ended in a database error.

Rubber Duck Pass: the three counts of `BUILD_COMPLETE` add up as the vocabulary asks.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: one concept, its test, and the call sites it breaks.
