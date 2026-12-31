# Sprint 062 — One type for each thing

---

```yaml
---
id: 062
status: closed
phase: 6
pass_kind: functional
---
```

---

## scope

The second pass of the restructure: each thing has one type, each fact one home, and no string stands in for a name.

---

## prerequisites

- 061

## context_files

- `process/planning/2026-12-30-restructure/PLAN-2026-12-30-restructure.md`

---

## signal contract

### Emits

- as before; the tags are the members of `Tag`

### Invariants

- `Tag` and the locked vocabulary hold the same names.

---

## artifact contract

### Files created / modified

- all of `sagerag/`, `sagerag/document.py`, `scripts/raw_strings.py`, the tests that built a result by hand

### Content assertions

- `scripts/raw_strings.py` lists nothing.

### Command exit codes

- `scripts/saved_outputs.py compare`, `lint-imports` and the quick tests return 0.

---

## observation contract

- The questions of both sets, asked again, give the same ranks and scores.

---

## done criteria

A reader finds what a passage is in one place, and a misspelled name is an error and not a silent `None`.

---

## outcome (closed 2026-12-31)

`Passage` and `Figure` replace six types; `FoundPassage`, `Candidate`, `PackEntry` and `PackInfo` replace dictionaries. There were 672 raw strings, 29 of them attributes looked up by name; there are none.

`Embedder` now gives a default for `embed_query` and `chunk_tokenizer`, so the build and the search need not ask whether an embedder has them. The tests' stubs take those defaults.

**A fault, found and mended here:** the commit of sprint 061 went to GitHub without `sagerag/packs/`, because the pattern `packs/` in `.gitignore` matched it. A clone of that commit does not run. The pattern now names the folder at the root, and a test checks that no source file is ignored.

Rubber Duck Pass: the signals of a build are the same set, in the same number.

## notes

- The public functions still take what they took. `build_pack` and `retrieve` get their settings types in the third pass.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: the design's file list, plus the tests and call sites the change breaks.
