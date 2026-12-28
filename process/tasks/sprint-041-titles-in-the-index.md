# Sprint 041 — the pack stores pages and indexes titles

---

```yaml
---
id: 041
status: closed
phase: 5
pass_kind: functional
---
```

---

## scope

Schema 3. `chunks` gains `title` and `part`; `fts_chunks` indexes title and text; a `pages` table holds every page or part. The embedded text is the title path, then the passage. The reranker reads the same.

---

## prerequisites

- 040

## context_files

- `process/planning/2026-12-27-lookup-and-reading-on/DESIGN-2026-12-27-lookup.md`
- `sagerag/schema.py`, `sagerag/build.py`, `sagerag/retrieval.py`, `sagerag/blocks.py`

---

## signal contract

### Emits

- the build_run and retrieve_run tags, unchanged

### Invariants

- The passage text returned to the reader has no title added.
- A schema-2 pack is still searched.

---

## artifact contract

### Files created / modified

- `sagerag/schema.py`, `sagerag/build.py`, `sagerag/retrieval.py`, `sagerag/blocks.py`, tests

### Content assertions

- A word found only in a title matches in keyword search.

### Command exit codes

- `.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0.

---

## observation contract

- A stub build of a text with no pages cites parts.

---

## done criteria

Search can match on where a passage sits as well as what it says.

---

## outcome (closed 2026-12-27)

Schema 3: `chunks.title`, `chunks.part`, `pages`, and `title` in `fts_chunks`. A word found only in a title matches. Rubber Duck Pass: the build and retrieve sequences are unchanged; no anomaly.

## notes

- A schema-2 pack is rebuilt whole at its next build.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: the design's file list, plus the tests and call sites the change breaks.
