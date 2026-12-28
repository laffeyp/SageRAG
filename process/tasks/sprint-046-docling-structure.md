# Sprint 046 — extraction keeps Docling's structure

---

```yaml
---
id: 046
status: closed
phase: 6
pass_kind: functional
---
```

---

## scope

With `structure="docling"`, `DoclingExtractor` turns on Docling's heading step, restores titles filed as page headers, and returns passages cut by Docling's `HybridChunker`, each with its heading path, page and kind. `structure="own"` returns what it returns now.

---

## prerequisites

- 045

## context_files

- `process/planning/2026-12-28-docling-ingestion/DESIGN-2026-12-28-docling-ingestion.md`
- `sagerag/extraction.py`
- installed source: `docling/models/stages/heading_hierarchy/`, `docling_core/transforms/chunker/`

---

## signal contract

### Emits

- none new

### Invariants

- `structure="own"` is unchanged.

---

## artifact contract

### Files created / modified

- `sagerag/extraction.py`, `sagerag/docling_headings.py`, tests, the Docling bridge mapping in `WORKING_AGREEMENT.md`

### Content assertions

- A page header is promoted only when a bookmark names it on that page and no heading does.

### Command exit codes

- `.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0.

---

## observation contract

- In Design Patterns, the passage "Provide a surrogate or placeholder" on page 227 has Proxy in its path, and Flyweight is not in it.

---

## done criteria

The structure Docling found reaches the passages.

---

## outcome (closed 2026-12-28)

`sagerag/docling_headings.py` and `docling_passages` in `sagerag/extraction.py`. In Design Patterns 11 patterns had lost their titles to page headers, and all 11 are back; page 227 is filed under Proxy. Checked over whole books, not sample pages, which found two more faults, both fixed: headings ranked above the chapter they stand in (74% of the passages in Design Patterns, 39% in Domain-Driven Design, 0% now in every book), and headings inside pictures. One guess was wrong and was taken out: that Docling's `title` label was the cause of the second.

Rubber Duck Pass: no signals in this sprint.

## notes

- Checked on whole books, not sample pages: Docling ranks bookmarked and other headings on separate scales.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: the design's file list, plus the tests and call sites the change breaks.
