# Sprint 057 — remove keeps the file

---

```yaml
---
id: 057
status: closed
phase: 6
pass_kind: functional
---
```

---

## scope

`sagerag remove` leaves a document out of a pack and never deletes the file.

---

## prerequisites

- 056

## context_files

- `sagerag/cli.py` (`_cmd_add`, `_cmd_remove`, `_cmd_build`), `sagerag/build.py`, `tests/test_remove.py`

---

## signal contract

### Emits

- `SOURCE_REMOVED`, as before

### Invariants

- No command deletes a file outside `packs/`.

---

## artifact contract

### Files created / modified

- `sagerag/cli.py`, `sagerag/build.py`, `tests/test_remove.py`, `README.md`

### Content assertions

- The registry entry lists what was removed under `left_out`, and a build passes those files over.
- Adding the folder again brings every document back; adding the one file brings back that one.

### Command exit codes

- `.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0.

---

## observation contract

- After `remove` and `build`, the file is on disk and not in the pack.

---

## done criteria

A person can point a pack at their own folder without risk to it.

---

## outcome (closed 2026-12-30)

`remove` deletes no file. The registry keeps `left_out`; a build passes those over; adding the folder again brings them back. The only deletions left in the code are of the build's own unfinished file.

Rubber Duck Pass: `SOURCE_REMOVED` as before.

## notes

- Found on 2026-12-30: `remove`, run on a pack made from `~/pdfs`, deleted three source PDFs. They were restored from another copy, and their hashes match those the build recorded.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: the design's file list, plus the tests and call sites the change breaks.
