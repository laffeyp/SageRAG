# Sprint 039 — title paths

---

```yaml
---
id: 039
status: closed
phase: 5
pass_kind: functional
---
```

---

## scope

A pure module that gives the title path at any offset of a document, from its headings, its outline and its page map.

---

## prerequisites

- 038

## context_files

- `process/planning/2026-12-27-lookup-and-reading-on/DESIGN-2026-12-27-lookup.md`
- `sagerag/chunking.py` (heading scan), `sagerag/extraction.py`

---

## signal contract

### Emits

- none

### Invariants

- The chunker is not changed.

---

## artifact contract

### Files created / modified

- `sagerag/titles.py`, `tests/test_titles.py`

### Content assertions

- "How It Works" on PDF page 200 of Fowler has "Lazy Load" in its path.

### Command exit codes

- `.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0.

---

## observation contract

- Run over the real extraction of every PDF, no passage inside an outline entry lacks that entry in its path.

---

## done criteria

Every passage knows where it sits in its book.

---

## outcome (closed 2026-12-27)

`sagerag/titles.py`. On the real books, "How It Works" now sits under its pattern, and Refactoring, which has no outline, gives "Move Field > Mechanics". Rubber Duck Pass: no signals.

## notes

- A source with real heading levels (Markdown) keeps the chunker's own path.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: the design's file list, plus the tests and call sites the change breaks.
