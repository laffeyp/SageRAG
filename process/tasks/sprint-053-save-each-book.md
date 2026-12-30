# Sprint 053 — Save each book

---

```yaml
---
id: 053
status: closed
phase: 6
pass_kind: functional
---
```

---

## scope

A build saves each book as it finishes, and the next build goes on from there.

---

## prerequisites

- 052

## context_files

- `process/planning/2026-12-30-big-packs/DESIGN-2026-12-30-big-packs.md`
- `sagerag/build.py`, `sagerag/schema.py`, `sagerag/display.py`, `tests/test_big_build.py`, `tests/test_display.py`

---

## signal contract

### Emits

- no new tag

### Invariants

- The old pack stays whole until the new one is finished.
- built + unchanged + skipped is the number of files with an outcome.

---

## artifact contract

### Files created / modified

- `sagerag/build.py`, `sagerag/schema.py`, `sagerag/display.py`, `tests/test_big_build.py`, `tests/test_display.py`

### Content assertions

- `pack.building.db` exists only while a new pack is unfinished.

### Command exit codes

- `.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0.

---

## observation contract

- A build stopped part way embeds nothing twice when run again.

---

## done criteria

A failure at one book costs that book only.

---

## outcome (closed 2026-12-30)

`build_pack` saves each source in a transaction of its own; `pack.building.db` takes the old pack's place at the end. A build of four real books was killed outright after the first was saved; the next run kept that one and read only the other three. The 83-book build was stopped after 7 books and went on from them. Workers end with the build, by Ctrl-C or kill. Books are saved in the order they finish, so passage numbers differ from build to build; search uses them only to break exact ties.

Two of the design's first numbers were wrong and are corrected there. A worker was put at 5 GB from two short books; long ones take 17 to 20. And page images were blamed for most of the memory; they were 8 GB of 25 in the longest book and 1.5 GB of 9.5 in a 337-page one.

Rubber Duck Pass: each source has one outcome, and `SOURCE_UNCHANGED` covers those kept from a stopped build.

## notes

- Grounds and rates are in the design.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: the design's file list, plus the tests and call sites the change breaks.
