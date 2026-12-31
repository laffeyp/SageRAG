# Sprint 060 — Tools for the restructure

---

```yaml
---
id: 060
status: closed
phase: 6
pass_kind: functional
---
```

---

## scope

What the four passes are checked with: saved outputs, the target of the first pass, and the rules.

---

## prerequisites

- 059

## context_files

- `process/planning/2026-12-30-restructure/PLAN-2026-12-30-restructure.md`

---

## signal contract

### Emits

- none

### Invariants

- No file in `sagerag/` changes.

---

## artifact contract

### Files created / modified

- `scripts/saved_outputs.py`, `scripts/saved_outputs.json`, `scripts/compare_with_target.py`, `ruff-form.toml`, `pyproject.toml`, `pass-1-target.json`

### Content assertions

- Every name in the package has a place in the target.

### Command exit codes

- `.venv/bin/python scripts/saved_outputs.py compare` returns 0.

---

## observation contract

- The comparison is run on code broken on purpose, and says so.

---

## done criteria

A change of behavior is seen before it is committed.

---

## outcome (closed 2026-12-30)

Two runs of the saved outputs are the same, builds and embeddings included. The code was broken on purpose in four places: the fusion constant, the length of a short passage, the rule for recurring headings, and the length of a part of a text file. The first sample, a ten-page PDF, missed the short passage; a 54-page book with bookmarks, tables and figures replaced it, and then each break was caught.

Rubber Duck Pass: no signal.

## notes

- `saved_outputs.json` holds hashes of the documents' text and not the text. It is made from the packs and files on one machine, so it is compared there.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: the design's file list, plus the tests and call sites the change breaks.
