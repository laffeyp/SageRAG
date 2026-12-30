# Sprint 050 — Only the book's words

---

```yaml
---
id: 050
status: closed
phase: 6
pass_kind: functional
---
```

---

## scope

Docling's picture labels are not written into passages or pages.

---

## prerequisites

- 049

## context_files

- `process/planning/2026-12-28-docling-ingestion/DESIGN-2026-12-28-docling-ingestion.md`
- `sagerag/extraction.py`, `sagerag/build.py`, `tests/test_docling_headings.py`, `tests/test_incremental_build.py`

---

## signal contract

### Emits

- no new tag; `SOURCE_CHUNKED` counts the passages stored

### Invariants

- Pictures are still classified, so logos are still skipped.

---

## artifact contract

### Files created / modified

- `sagerag/extraction.py`, `sagerag/build.py`, `tests/test_docling_headings.py`, `tests/test_incremental_build.py`

### Content assertions

- `include_picture_classification` is False wherever a document is turned to text.
- `SCHEMA_VERSION` is "4".

### Command exit codes

- `.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0.

---

## observation contract

- In a rebuilt pack, no line of a passage or page is a picture label.

---

## done criteria

A passage holds the book's words and nothing the picture classifier said.

---

## outcome (closed 2026-12-29)

No line of any passage or page in `git` or `books` is a picture label; before, the labels were in 24% and 15% of their passages. In `sw-arch` 32% became 0.1%, and the two books' passages left are Head First's own diagrams, which print the word "Calendar" on an appliance and "Icon" beside a class. The setting was Docling's all along; the checks of sprint 049 looked for missing text and not for added text.

Rubber Duck Pass: no signal changed. Pictures are still classified, and `FIGURE_SKIPPED` is still emitted for logos.

## notes

- Grounds and measurements are in the design, "Two faults found on 2026-12-29".

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: the design's file list, plus the tests and call sites the change breaks.
