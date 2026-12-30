# Sprint 054 — One walk for the pages

---

```yaml
---
id: 054
status: closed
phase: 6
pass_kind: functional
---
```

---

## scope

The text of every page comes from one walk of the document.

---

## prerequisites

- 053

## context_files

- `process/planning/2026-12-30-big-packs/DESIGN-2026-12-30-big-packs.md`
- `sagerag/extraction.py`, `tests/test_docling_headings.py`

---

## signal contract

### Emits

- no new tag

### Invariants

- No word of a page is lost.

---

## artifact contract

### Files created / modified

- `sagerag/extraction.py`, `tests/test_docling_headings.py`

### Content assertions

- `export_to_markdown(page_no=...)` is not called.

### Command exit codes

- `.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0.

---

## observation contract

- Page texts match those of the walk per page.

---

## done criteria

Page text costs the same per page in a long book as in a short one.

---

## outcome (closed 2026-12-30)

A 400-page book took 48 to 74 seconds to cut into pages and takes 0.3. The text was the same on 314 of 315 pages compared; the other gained 48 words of the book. Pictures cut page by page are pixel for pixel those cut before, on the 26 of Building Microservices.

Rubber Duck Pass: no signal changed.

## notes

- Grounds and rates are in the design.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: the design's file list, plus the tests and call sites the change breaks.
