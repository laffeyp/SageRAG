# Sprint 058 — Nothing is lost by a command

---

```yaml
---
id: 058
status: closed
phase: 6
pass_kind: functional
---
```

---

## scope

No command loses a source file, or hours of building, without being asked twice.

---

## prerequisites

- 057

## context_files

- `sagerag/build.py`, `sagerag/cli.py`, `tests/test_remove.py`, `tests/test_incremental_build.py`, `tests/test_big_build.py`, `README.md`

---

## signal contract

### Emits

- no new tag

### Invariants

- A document missing from the folder stays in the pack; only `remove` takes one out.
- A changed file that cannot be read keeps its old passages.
- `add` does not point an existing pack at another folder.

---

## artifact contract

### Files created / modified

- `sagerag/build.py`, `sagerag/cli.py`, `tests/test_remove.py`, `tests/test_incremental_build.py`, `tests/test_big_build.py`, `README.md`

### Content assertions

- `remove` asks first; without a terminal it needs `--yes`.
- A rebuilt pack leaves the one before it as `pack.previous.db`.

### Command exit codes

- `.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0.

---

## observation contract

- A build over an emptied folder leaves the pack as it was.

---

## done criteria

An unplugged drive, a mistyped name or a changed setting costs nothing that cannot be got back.

---

## outcome (closed 2026-12-30)

A build over an emptied folder leaves the pack as it was and names what is missing. `remove` asks first, and without a terminal needs `--yes`. A rebuilt pack leaves the one before it as `pack.previous.db`; one generation is kept. `add` refuses a name that belongs to another folder. A changed file that cannot be read keeps its old passages.

There is no command that deletes a pack.

Rubber Duck Pass: `SOURCE_REMOVED` now comes only from `remove` and from a document left out.

## notes

- This changes sprint 018, by which a build dropped what was no longer in the folder.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: the design's file list, plus the tests and call sites the change breaks.
