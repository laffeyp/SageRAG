# Sprint 037 — vocabulary v0.7: pages, prompts, resources

---

```yaml
---
id: 037
status: closed
phase: 5
pass_kind: architecture
---
```

---

## scope

Write `signals/0.7.json` from 0.6. Adopt the five open serve proposals: `PROMPT_LISTED`, `PROMPT_ACTIVATED`, `SESSION_PACKS_CHANGED`, `RESOURCE_LISTED`, `RESOURCE_READ`. Add `PAGE_OPENED` and `PAGE_REFUSED`. Give `SOURCE_CHUNKED` an optional `dropped_count`, so text left out of the index leaves a trace.

---

## prerequisites

- 036

## context_files

- `process/planning/2026-12-27-lookup-and-reading-on/DESIGN-2026-12-27-lookup.md`
- `signals/0.6.json`, `signals/proposals.json`

---

## signal contract

### Emits

- none; no emit site changes until 040

### Invariants

- 0.6 is unchanged on disk.
- 32 tags become 39; every 0.6 tag is carried forward.

---

## artifact contract

### Files created / modified

- `signals/0.7.json`, `signals/0.7-rationale.md`, `sagerag/vocab/0.7.json`, `signals/proposals.json`, `sagerag/signals.py`, `sagerag/build.py`

### Content assertions

- `signals/0.7.json` has 39 tags and matches the packaged copy byte for byte.

### Command exit codes

- `.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0.

---

## observation contract

- The existing traces still validate under 0.7.

---

## done criteria

The locked vocabulary is 0.7.

---

## outcome (closed 2026-12-27)

`signals/0.7.json` has 39 tags, matches the packaged copy byte for byte, and carries every 0.6 tag. Rubber Duck Pass: no emit site changed in this sprint, so there was no trace to walk; the 174 quick tests ran under 0.7.

## notes

- `TOOL_CALLED` may now be followed by a page tag as well as `QUERY_RECEIVED`.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: the design's file list, plus the tests and call sites the change breaks.
