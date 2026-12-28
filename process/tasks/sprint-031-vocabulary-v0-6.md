# Sprint 031 — vocabulary v0.6: a pack has no type

---

```yaml
---
id: 031
status: closed
phase: 4
pass_kind: architecture
---
```

---

## scope

Write `signals/0.6.json` from 0.5 with the pack type removed. `CONTEXT_BLOCK_BUILT.block_kind` takes one value, `CONTEXT`, and the tag loses `pack_type`. `SOURCE_REGISTERED` and `BUILD_STARTED` lose the required `pack_type` and gain an optional free `label`. `PROFILE_REQUESTED`, `PROFILE_WRITTEN`, the `profile` category, the `Profile` entity, the `ProfileGenerator` operator and the style-only conditional are retired. The code's default vocabulary and `VOCAB_VERSION` move to 0.6, and every emit site matches.

---

## prerequisites

- 030

## context_files

- `process/planning/2026-12-11-sagerag-reshape/DESIGN-2026-12-11-sagerag-reshape.md`
- `signals/0.5.json`, `signals/0.5-rationale.md`
- `sagerag/signals.py`, `sagerag/build.py`, `sagerag/cli.py`, `sagerag/retrieval.py`

---

## signal contract

### Emits

- `BUILD_STARTED(pack_name, vocab_version[, label])`
- `SOURCE_REGISTERED(name, dir_path[, label])`
- `CONTEXT_BLOCK_BUILT(pack_name, block_kind=CONTEXT, chunk_count)`

### Invariants

- `signals/0.5.json` is unchanged on disk.
- No tag is added; 34 tags become 32.

---

## artifact contract

### Files created / modified

- `signals/0.6.json`, `signals/0.6-rationale.md`, `sagerag/vocab/0.6.json`, `signals/proposals.json`
- `sagerag/signals.py`, `sagerag/build.py`; emit sites in `sagerag/cli.py`, `sagerag/retrieval.py`

### Content assertions

- `signals/0.6.json` parses, has 32 tags, and is byte-identical to `sagerag/vocab/0.6.json`.
- No tag in 0.6 declares `pack_type`.

### Command exit codes

- `.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0.

---

## observation contract

- A stub build and retrieve emit only what 0.6 allows; the strict emitter raises otherwise.

---

## done criteria

The locked vocabulary is 0.6 and the code emits against it.

---

## outcome (closed 2026-12-27)

`signals/0.6.json` has 32 tags and matches `sagerag/vocab/0.6.json` byte for byte; no tag declares `pack_type`. The question of label or nothing went to a free optional `label` (decision in `BLACKBOARD.md`, 2026-12-27). The five sprints were tested together: 158 quick tests and 19 real-backend and whole-book tests pass; the captioning result is in `BLACKBOARD.md`.

## notes

- The design left one question to this sprint: keep `pack_type` as a free label or drop it. Resolved in `BLACKBOARD.md`: a free `label`, optional, that no code branches on.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.6.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: the design's file list, plus the tests and call sites the change breaks.
