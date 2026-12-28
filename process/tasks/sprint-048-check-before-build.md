# Sprint 048 — sagerag check

---

```yaml
---
id: 048
status: closed
phase: 6
pass_kind: functional
---
```

---

## scope

`sagerag check <folder|file>` reports, for each PDF, what a person should look at before building.

---

## prerequisites

- 047

## context_files

- `process/planning/2026-12-28-docling-ingestion/DESIGN-2026-12-28-docling-ingestion.md`
- `sagerag/extraction.py` (`pdf_outline`, `_pdf_needs_ocr`)

---

## signal contract

### Emits

- none; it reads and reports, like `fetch`

### Invariants

- It writes nothing.

---

## artifact contract

### Files created / modified

- `sagerag/checking.py`, `sagerag/cli.py`, `sagerag/display.py`, tests

### Content assertions

- Main help lists `check`.

### Command exit codes

- `.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0.

---

## observation contract

- Run on `corpora/`, it names Refactoring as having no bookmarks.

---

## done criteria

A person knows which books need care before the slow step.

---

## outcome (closed 2026-12-28)

`sagerag check` reads the ten books of `sw-arch` in about a second. It names Refactoring (no bookmarks) and Head First and Release It! (few). Writing it showed that a Contents bookmark does not say where the contents end: in Release It! the next bookmark is 15 pages on, and the packs of sprint 045 had lost its first chapter. Contents pages are now known by Docling's label and headings, and only the index by its bookmark. Rubber Duck Pass: it emits nothing.

## notes

- Plain lines in a pipe, a table at a terminal.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: the design's file list, plus the tests and call sites the change breaks.
