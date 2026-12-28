# Sprint 033 — the --template parameter

---

```yaml
---
id: 033
status: closed
phase: 4
pass_kind: functional
---
```

---

## scope

`query`, `serve` and `repl` take `--template FILE`. The file holds `{{passages}}` where the passages go, and may hold `{{pack}}`. Unset, the commentary template is used. A missing file, or one with no `{{passages}}`, prints one error line and exits 1 before any model loads.

---

## prerequisites

- 032

## context_files

- `process/planning/2026-12-11-sagerag-reshape/DESIGN-2026-12-11-sagerag-reshape.md`
- `sagerag/cli.py`, `sagerag/retrieval.py`, `sagerag/server.py`, `sagerag/blocks.py`

---

## signal contract

### Emits

- none new

### Invariants

- A bad template never reaches retrieval.

---

## artifact contract

### Files created / modified

- `sagerag/cli.py`, `sagerag/retrieval.py`; `sagerag/server.py` carries the template to `retrieve`

### Content assertions

- `sagerag query --help`, `serve --help` and `repl --help` list `--template`.

### Command exit codes

- `.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0.
- `sagerag query <pack> q --template <file without marker>` returns 1.

---

## observation contract

- A query with a user template prints that file's text with the passages in place.
- A served call with a user template returns the filled template.

---

## done criteria

The user's file decides what the passages are for.

---

## outcome (closed 2026-12-27)

`query`, `repl` and `serve` take `--template FILE`. A bad file exits 1 on all three before a model loads. `serve` reads the file before `--dir` moves the process. A real client over stdio got a user's template filled for two packs in one call. The five sprints were tested together: 158 quick tests and 19 real-backend and whole-book tests pass; the captioning result is in `BLACKBOARD.md`.

## notes

- The command line reads the file, not `retrieve`, so the error comes before the models load. `retrieve` takes the text.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.6.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: the design's file list, plus the tests and call sites the change breaks.
