# Sprint 061 — Files and packages

---

```yaml
---
id: 061
status: closed
phase: 6
pass_kind: functional
---
```

---

## scope

The first pass of the restructure: every function, class and constant is moved to its file, unchanged.

---

## prerequisites

- 060

## context_files

- `process/planning/2026-12-30-restructure/PLAN-2026-12-30-restructure.md`, `pass-1-target.json`

---

## signal contract

### Emits

- as before

### Invariants

- No function's code changes, but for where it imports from.

---

## artifact contract

### Files created / modified

- all of `sagerag/`, `tests/`, the imports of `eval/`, `.importlinter`, `tests/test_structure.py`

### Content assertions

- `scripts/compare_with_target.py` finds no difference.

### Command exit codes

- `scripts/saved_outputs.py compare`, `lint-imports` and the quick tests return 0.

---

## observation contract

- The questions of both sets, asked again, give the same ranks.

---

## done criteria

A person can tell indexing from retrieval by looking at the folders.

---

## outcome (closed 2026-12-30)

Twenty-two files in one folder became 33 in seven packages, with `signals.py` and `exceptions.py` shared at the top. A script did the moving, in one commit and not one for each piece: it cut each piece out whole, and the comparison program then checked all 263 against the starting commit. No two modules import each other, and the packages import only what the plan allows.

Tests that named an old file or patched an old module were changed to name the new one. No assertion about behavior was changed. Six tests of the layout are new.

Rubber Duck Pass: the signals of a build and of the server are as they were.

## notes

- Private functions are imported across packages in places (`retrieval` uses `_dense` and `_fetch` of `packs`). The third pass ends that.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: the design's file list, plus the tests and call sites the change breaks.
