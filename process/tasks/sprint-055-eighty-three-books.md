# Sprint 055 — Confirm on 83 books

---

```yaml
---
id: 055
status: closed
phase: 6
pass_kind: functional
---
```

---

## scope

One pack of 83 books is built, searched and scored.

---

## prerequisites

- 054

## context_files

- `process/planning/2026-12-30-big-packs/DESIGN-2026-12-30-big-packs.md`
- this card, `BLACKBOARD.md`

---

## signal contract

### Emits

- no new tag

### Invariants

- Existing packs are not changed.

---

## artifact contract

### Files created / modified

- this card, `BLACKBOARD.md`

### Content assertions

- The results are on this card.

### Command exit codes

- `.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0.

---

## observation contract

- Build time, peak memory, search time, and the 176 `sw-arch` questions asked of the big pack.

---

## done criteria

The numbers agree with the design's, or the design is corrected.

---

## outcome (closed 2026-12-30)

`~/pdfs`: 83 books, 31,578 pages with text, 47,058 passages. None skipped. Row counts, vectors and the keyword index agree.

| | `sw-arch` | 83 books |
|---|---|---|
| Passages | 4,485 | 46,397 |
| Vector search | 6 ms | 61 ms |
| Keyword search | 3 ms | 16 ms |
| Whole search, with reranking | 3.4 s | 3.3 s |
| Answer phrase in the first 5 | 47% | 42% |
| Answer phrase in the first 10 | 60% | 53% |
| Right book first | 91% | 81% |
| Right book in the first 5 | 98% | 96% |

Both were scored on the 176 `sw-arch` questions, while the last book was still being read, so the big pack had 82 of its books and the times are a little high. An answer found in a book `sw-arch` does not have counts as a miss.

Build: 3 h 29 min for 76 books, after 7 in the first run. The main process stayed at 5 GB from the first book to the last. All workers together peaked at 112 GB of 128, without swapping.

At 500 books, by these rates: about 283,000 passages, 0.4 s for vector search and no change in reranking. Build time is about 20 hours at this mix.

**Scanned books are the slow part.** The last hour was one 603-page scan. Docling uses Apple's recognizer on a Mac when `ocrmac` is installed; it is not, so RapidOCR runs on the processor.

After the run, a book was queued ahead for each worker, since one had been idle while the main process embedded. That change is covered by the quick tests and has not been timed.

Rubber Duck Pass over the trace: 76 read, 76 extracted, 76 chunked, 7 unchanged, one `BUILD_COMPLETE`.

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
