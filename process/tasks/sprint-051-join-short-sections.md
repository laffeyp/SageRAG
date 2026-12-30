# Sprint 051 — Join short sections

---

```yaml
---
id: 051
status: closed
phase: 6
pass_kind: functional
---
```

---

## scope

A passage under 25 tokens is joined to a neighbor it belongs with.

---

## prerequisites

- 050

## context_files

- `process/planning/2026-12-28-docling-ingestion/DESIGN-2026-12-28-docling-ingestion.md`
- `sagerag/extraction.py`, `tests/test_docling_headings.py`

---

## signal contract

### Emits

- no new tag; `SOURCE_CHUNKED` counts the passages stored

### Invariants

- No word is lost by joining.
- No joined passage is over the token limit.

---

## artifact contract

### Files created / modified

- `sagerag/extraction.py`, `tests/test_docling_headings.py`

### Content assertions

- `SHORT_PASSAGE` is 25.

### Command exit codes

- `.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0.

---

## observation contract

- In Design Patterns, "Also Known As: Policy" is in one passage with the text beside it.

---

## done criteria

No passage under 25 tokens stands alone where a neighbor it belongs with has room.

---

## outcome (closed 2026-12-29)

"Also Known As: Policy" is now in one passage with Strategy's Intent. Passages under 25 tokens: `sw-arch` 6.1% to 0.2%, `books` 5.6% to 0.1%, `git` 1.6% to 0.1%. No passage is over the limit.

Rubber Duck Pass: `SOURCE_CHUNKED.chunk_count` is counted after joining, so it is the number stored. Joining is not a drop and is not in `dropped_count`.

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
