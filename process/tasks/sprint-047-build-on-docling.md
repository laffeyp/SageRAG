# Sprint 047 — the build uses Docling's passages; the setting

---

```yaml
---
id: 047
status: closed
phase: 6
pass_kind: functional
---
```

---

## scope

The build indexes the passages Docling cut. `sagerag add --structure docling|own` chooses; `docling` is the default.

---

## prerequisites

- 046

## context_files

- `process/planning/2026-12-28-docling-ingestion/DESIGN-2026-12-28-docling-ingestion.md`
- `sagerag/build.py`, `sagerag/cli.py`

---

## signal contract

### Emits

- the build_run tags, unchanged

### Invariants

- Text and Markdown files are chunked as before.

---

## artifact contract

### Files created / modified

- `sagerag/build.py`, `sagerag/cli.py`, tests

### Content assertions

- `pack.json` records `structure`; changing it rebuilds the pack.

### Command exit codes

- `.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0.

---

## observation contract

- A stub build in each setting.

---

## done criteria

Docling's structure is what is searched.

---

## outcome (closed 2026-12-28)

The build indexes Docling's passages; `--structure own` keeps the earlier rules. Rubber Duck Pass over the rebuild: every source ends in one `SOURCE_CHUNKED` with `dropped_count`; no anomaly. A build now always writes to `packs/<name>/`; see the fault recorded in `BLACKBOARD.md`, 2026-12-28.

## notes

- Docling's chunker has no overlap between passages; ours had 15%.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: the design's file list, plus the tests and call sites the change breaks.
