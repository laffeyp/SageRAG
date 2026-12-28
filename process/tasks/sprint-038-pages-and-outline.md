# Sprint 038 — extraction returns whole pages and the outline

---

```yaml
---
id: 038
status: closed
phase: 5
pass_kind: functional
---
```

---

## scope

`ExtractResult` gains `pages`, the text of each page with its tables, and `outline`, the PDF's bookmarks as level, title and page.

---

## prerequisites

- 037

## context_files

- `process/planning/2026-12-27-lookup-and-reading-on/DESIGN-2026-12-27-lookup.md`
- `sagerag/extraction.py`

---

## signal contract

### Emits

- none new

### Invariants

- The Markdown the chunker sees, the page map and the tables are unchanged.

---

## artifact contract

### Files created / modified

- `sagerag/extraction.py`, `tests/test_extraction.py`

### Content assertions

- `pdf_outline` returns [] for a file with no outline, a non-PDF, or an unreadable file.

### Command exit codes

- `.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0.

---

## observation contract

- On the Fowler PDF, the outline has 122 entries and page 200 holds "Lazy Load".

---

## done criteria

A page can be read back, and the book's own structure is known.

---

## outcome (closed 2026-12-27)

`ExtractResult` carries `pages` and `outline`. On the Fowler PDF the outline has 122 entries and Lazy Load is on page 200. The code came before the card (hand-author log). Rubber Duck Pass: no signals.

## notes

- The code change was made before this card was written; see the hand-author log in `WORKING_AGREEMENT.md`.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: the design's file list, plus the tests and call sites the change breaks.
