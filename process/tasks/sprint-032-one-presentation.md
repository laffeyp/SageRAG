# Sprint 032 — one presentation: passages in a template

---

```yaml
---
id: 032
status: closed
phase: 4
pass_kind: functional
---
```

---

## scope

Replace the two block formats in `sagerag/blocks.py` with `fill_template(passages, template)`. Ship the default as `sagerag/templates/commentary.txt`: a heading naming the pack, then each passage as `[n] citation` and its text. No instruction line; "use as fact" is gone.

---

## prerequisites

- 031

## context_files

- `process/planning/2026-12-11-sagerag-reshape/DESIGN-2026-12-11-sagerag-reshape.md`
- `sagerag/blocks.py`, `sagerag/retrieval.py`, `pyproject.toml`

---

## signal contract

### Emits

- `CONTEXT_BLOCK_BUILT`, unchanged from 031

### Invariants

- The four citation forms are unchanged.
- A passage holding a marker's text is printed as it stands, not filled.

---

## artifact contract

### Files created / modified

- `sagerag/blocks.py`, `sagerag/templates/__init__.py`, `sagerag/templates/commentary.txt`, `pyproject.toml` (package data)

### Content assertions

- `grep -rn 'KNOWLEDGE_CONTEXT\|STYLE_CONTEXT\|as fact' sagerag/*.py sagerag/templates` finds nothing.
- The template file is declared as package data.

### Command exit codes

- `.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0.

---

## observation contract

- A stub retrieve returns a block that opens with the heading and holds `[1] b.md > Beta` and its text.

---

## done criteria

There is one block format and it lives in a text file.

---

## outcome (closed 2026-12-27)

`fill_template(passages, template, pack_name=...)` replaced `build_block`. Both markers are filled in one pass, so marker text inside a passage is left alone. A wheel built from the tree carries `templates/commentary.txt`. The five sprints were tested together: 158 quick tests and 19 real-backend and whole-book tests pass; the captioning result is in `BLACKBOARD.md`.

## notes

- The heading names the pack through a second marker, `{{pack}}`, because a call over several packs returns one part per pack and each part must say which pack it came from.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.6.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: the design's file list, plus the tests and call sites the change breaks.
