# Sprint 034 — one retrieval path

---

```yaml
---
id: 034
status: closed
phase: 4
pass_kind: functional
---
```

---

## scope

Remove the style branch and `_style_sample` from `retrieve`. Every pack is embedded, searched, fused and reranked by the query. The server returns one filled template per pack.

---

## prerequisites

- 033

## context_files

- `process/planning/2026-12-11-sagerag-reshape/DESIGN-2026-12-11-sagerag-reshape.md`
- `sagerag/retrieval.py`, `sagerag/server.py`
- `tests/test_retrieval.py`, `tests/test_style_pack.py`, `tests/test_served_real.py`

---

## signal contract

### Emits

- Per pack: `QUERY_EMBEDDED`, `DENSE_RANKED`, `KEYWORD_RANKED`, `RESULTS_FUSED`, `CONTEXT_BLOCK_BUILT`

### Invariants

- The ranking for a former knowledge pack is unchanged.

---

## artifact contract

### Files created / modified

- `sagerag/retrieval.py`, `sagerag/server.py`

### Content assertions

- `grep -n 'style' sagerag/retrieval.py sagerag/server.py` finds nothing.

### Command exit codes

- `.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0.
- `.venv/bin/python -m pytest -m through_real -q` returns 0.

---

## observation contract

- Two packs in one call each emit the full per-pack sequence.
- A pack of prose returns different passages for different questions.

---

## done criteria

No pack skips the search.

---

## outcome (closed 2026-12-27)

The style branch and `_style_sample` are gone. On one question to each of the five packs, the old and new code returned the same passages, order and scores. The five sprints were tested together: 158 quick tests and 19 real-backend and whole-book tests pass; the captioning result is in `BLACKBOARD.md`.

## notes

- The design drops the query-independent style sample on purpose; the voice note moves into the user's template.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.6.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: the design's file list, plus the tests and call sites the change breaks.
