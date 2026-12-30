# Sprint 052 — Rebuild and compare

---

```yaml
---
id: 052
status: closed
phase: 6
pass_kind: functional
---
```

---

## scope

The packs are rebuilt and measured against those of sprint 049.

---

## prerequisites

- 051

## context_files

- `process/planning/2026-12-28-docling-ingestion/DESIGN-2026-12-28-docling-ingestion.md`
- `eval/metrics.json`, `BLACKBOARD.md`

---

## signal contract

### Emits

- no new tag; `SOURCE_CHUNKED` counts the passages stored

### Invariants

- No book loses text.

---

## artifact contract

### Files created / modified

- `eval/metrics.json`, `BLACKBOARD.md`

### Content assertions

- `eval/metrics.json` names both question sets.

### Command exit codes

- `.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0.

---

## observation contract

- Share of short passages, share with picture labels, page coverage and question scores, before and after.

---

## done criteria

The numbers are on this card, in percentages.

---

## outcome (closed 2026-12-29)

Percentage of questions where the results contained the question's answer phrase, word for word.

| Pack | Results checked | Sprint 049 | Now |
|---|---|---|---|
| `sw-arch` (176 questions) | first 5 | 45% | 47% |
| `sw-arch` (176 questions) | first 10 | 57% | 60% |
| `writing-focus` (25 questions) | first 5 | 60% | 60% |
| `writing-focus` (25 questions) | first 10 | 76% | 76% |

The gain on `sw-arch` is a few questions and may be chance. Page coverage is level or better in every book.

**Not met in full: "no book loses text".** Nine headings with no text of their own, most of them titles of pictures, were in a passage only because the picture's label gave them a body. With the label gone they are in no passage. They are still on the stored page, so `open` shows them. In `books` 1, in `sw-arch` 8. Docling's chunker has `always_emit_headings` for this; it is not tried.

Rubber Duck Pass over the rebuild: every build opens and closes, and no source is skipped.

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
