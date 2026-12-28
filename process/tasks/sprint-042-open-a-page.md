# Sprint 042 — open a page, for a person

---

```yaml
---
id: 042
status: closed
phase: 5
pass_kind: functional
---
```

---

## scope

`sagerag open <pack> <document> <page>` prints a page. In the REPL, `:open <n>` opens the page of passage n, `:next` and `:back` turn pages.

---

## prerequisites

- 041

## context_files

- `process/planning/2026-12-27-lookup-and-reading-on/DESIGN-2026-12-27-lookup.md`
- `sagerag/cli.py`, `sagerag/display.py`

---

## signal contract

### Emits

- `PAGE_OPENED`, `PAGE_REFUSED`

### Invariants

- A document may be named without its exact spelling when only one matches.

---

## artifact contract

### Files created / modified

- `sagerag/reading.py`, `sagerag/cli.py`, `sagerag/display.py`, tests

### Content assertions

- Main help and the REPL list show the new commands.

### Command exit codes

- `.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0.

---

## observation contract

- `sagerag open` on a page past the end exits 1 and names the last page.

---

## done criteria

A reference can be followed.

---

## outcome (closed 2026-12-27)

`sagerag open`; `:open <n>`, `:next`, `:back`. Rubber Duck Pass: each page shown fires one `PAGE_OPENED` without `limit`; a page past the end fires `PAGE_REFUSED(unknown_page)`. No anomaly.

## notes

- A pack built before schema 3 says to rebuild it.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: the design's file list, plus the tests and call sites the change breaks.
