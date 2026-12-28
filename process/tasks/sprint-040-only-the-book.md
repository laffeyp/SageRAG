# Sprint 040 — only the book's text

---

```yaml
---
id: 040
status: closed
phase: 5
pass_kind: functional
---
```

---

## scope

Contents pages, as text or tables, and the back index are left out of the index. Model-written captions are off unless the pack was added with `--captions`.

---

## prerequisites

- 039

## context_files

- `process/planning/2026-12-27-lookup-and-reading-on/DESIGN-2026-12-27-lookup.md`
- `sagerag/build.py`, `sagerag/titles.py`, `sagerag/cli.py`

---

## signal contract

### Emits

- `SOURCE_CHUNKED(rel_path, chunk_count, dropped_count)`
- `FIGURE_UNCAPTIONED(reason=captions_off)`

### Invariants

- Figures and the book's own captions are kept.

---

## artifact contract

### Files created / modified

- `sagerag/titles.py`, `sagerag/build.py`, `sagerag/cli.py`, tests

### Content assertions

- `sagerag add --help` lists `--captions`.

### Command exit codes

- `.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0.

---

## observation contract

- Over the real extractions, no page of a chapter's prose is dropped: every drop is on a page inside a contents or index entry, or is a run of lines ending in page numbers.

---

## done criteria

The index holds the book and nothing else.

---

## outcome (closed 2026-12-27)

Checked on every book by listing each drop. Two faults were found and fixed. The filter from 2026-12-10 took quotations that trail off in dots for a contents page and had dropped real passages of The King's English; it now needs a page number after the dots. A numbered list on page 294 of Head First was dropped; page lists now count only near the front or back. Rubber Duck Pass: `SOURCE_CHUNKED.dropped_count` fires for every source; `FIGURE_UNCAPTIONED(captions_off)` fires for each figure kept without a caption. That tag is an incident, and with captions off it is now the normal case: recorded as drift to watch.

## notes

- Opening a contents page by number still works; it is only kept out of search.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: the design's file list, plus the tests and call sites the change breaks.
