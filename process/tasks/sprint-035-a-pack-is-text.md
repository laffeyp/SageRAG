# Sprint 035 — a pack is text

---

```yaml
---
id: 035
status: closed
phase: 4
pass_kind: functional
---
```

---

## scope

`sagerag add <dir> --name N` needs no type; `--for LABEL` records an optional note. The registry and `pack.json` carry the label, not a type. A new pack builds into `packs/<name>/`. Packs already built in `packs/<name>.knowledge/` or `.style/` are found and updated where they are.

---

## prerequisites

- 034

## context_files

- `process/planning/2026-12-11-sagerag-reshape/DESIGN-2026-12-11-sagerag-reshape.md`
- `sagerag/cli.py`, `sagerag/build.py`, `sagerag/server.py`
- `WORKING_AGREEMENT.md` home registry: pack discovery belongs in `sagerag/pack.py`

---

## signal contract

### Emits

- `SOURCE_REGISTERED`, `BUILD_STARTED`, with `label` only when given

### Invariants

- The five packs on disk answer without a rebuild.
- No code branches on the label.

---

## artifact contract

### Files created / modified

- `sagerag/cli.py`, `sagerag/build.py`, `sagerag/pack.py`, `sagerag/server.py`
- `eval/*.py`, `corpus.json`, `README.md`, the runbook, `WORKING_AGREEMENT.md`, the planning index

### Content assertions

- `sagerag add --help` shows no `type` argument.
- `sagerag/pack.py` is the only code that names the old directory suffixes.

### Command exit codes

- `.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0.
- `.venv/bin/python -m pytest -m through_real -q` returns 0.

---

## observation contract

- `sagerag packs` lists the five existing packs with their chunk counts.
- `sagerag query sw-arch` answers from the existing pack.

---

## done criteria

`knowledge` and `style` are gone from what a user types or reads.

---

## outcome (closed 2026-12-27)

`sagerag add <dir> --name N [--for LABEL]`. New packs build into `packs/<name>/`; the five older ones answer from `packs/<name>.knowledge/`, and an old pack rebuilt in a test was updated in place with no file re-chunked. `--description` and `--description-file` are gone. The five sprints were tested together: 158 quick tests and 19 real-backend and whole-book tests pass; the captioning result is in `BLACKBOARD.md`.

## notes

- `--description` and `--description-file` go with the style type; the same words now go in a template.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.6.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: the design's file list, plus the tests and call sites the change breaks.
