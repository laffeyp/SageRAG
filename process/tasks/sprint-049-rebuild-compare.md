# Sprint 049 — rebuild with Docling's structure and compare

---

```yaml
---
id: 049
status: closed
phase: 6
pass_kind: observation
---
```

---

## scope

Rebuild the five packs with `structure=docling` and score them beside the packs of sprint 045.

---

## prerequisites

- 048

## context_files

- `process/planning/2026-12-28-docling-ingestion/DESIGN-2026-12-28-docling-ingestion.md`
- `eval/run.py`

---

## signal contract

### Emits

- the build_run tags

### Invariants

- The packs of sprint 045 are kept until the new ones are measured.

---

## artifact contract

### Files created / modified

- `eval/metrics.json`, `BLACKBOARD.md`

### Content assertions

- Scores for both are recorded, in percentages.

### Command exit codes

- `.venv/bin/python -m pytest -m through_real -q` returns 0.

---

## observation contract

- Every bookmarked title is in the path of at least one passage, or is listed as missing.

---

## done criteria

The better structure is the one in use.

---

## outcome (closed 2026-12-28)

Percentage of questions where the results contained the question's answer phrase, word for word. A right answer in other words counts as a miss.

| Pack | Results checked | 10 December | Sprint 045 | Docling's structure |
|---|---|---|---|---|
| `sw-arch` (176 questions) | first 5 | 41% | 45% | 45% |
| `sw-arch` (176 questions) | first 10 | 53% | 59% | 57% |
| `writing-focus` (25 questions) | first 5 | 64% | 60% | 60% |
| `writing-focus` (25 questions) | first 10 | 72% | 76% | 76% |

`writing-focus` is plain text and does not go through Docling. The score is level with sprint 045. It cannot see what this phase changed: right labels and recovered pages.

Pages with none of their text in the pack: Head First 73 before, 1 now; Release It! 12 before, 1 now, a contents page. What is left in the other books is contents pages, a list of contributors, and photo credits. Head First is still at 85% of its sampled text.

Bookmarked titles in no passage's path, other than covers, contents, copyright pages and glossary letters: G35 in Clean Code, whose bookmark is misspelled; Part IV and Chapter 18 in Clean Architecture.

Lazy Load, for the plain-words question, is fifth.

Rubber Duck Pass: the traces open and close as they should; no source is skipped.

## notes

- If `own` scores higher, that is recorded and the default is reconsidered.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: the design's file list, plus the tests and call sites the change breaks.
