# Sprint 067 — The read loop is a class with a table of commands

---

```yaml
---
id: 067
status: closed
phase: 6
pass_kind: functional
---
```

---

## scope

`Repl` holds the state of the loop, and each command is a method found in a table.

Refactoring: Extract Class; Replace Conditional with a table of functions.

---

## prerequisites

- 065

## context_files

- `sdd-kit-3/AGENTS.md`
- `process/planning/2026-12-30-restructure/SKELETON-2026-12-31-pass-3.md`
- `process/planning/2026-12-30-restructure/PLAN-2026-12-30-restructure.md`, sections 2 and 3
- `/Users/peterlaffey/Documents/Claude/Projects/Agent Orchestration/standards/python-form.md`, rules 11 to 21
- `sagerag/cli/repl.py`, `sagerag/cli/commands.py`, `sagerag/cli/display.py`
- `tests/cli/`, `tests/packs/test_pages.py`

---

## what to do

1. Write `Repl` in `sagerag/cli/repl.py`, as the skeleton has it. It holds the built packs, the active one, the `SearchSettings`, the passages last shown and their pack, and the page last opened.
2. Each command is a method that takes its one argument or None. A table maps what is typed, short forms included, to the method. An unknown word that names a built pack switches to it; any other gets the message it gets now.
3. The functions `repl.py` takes from `commands.py` lose their leading underscore.
4. Test by typing, as `tests/packs/test_pages.py` does: every command with a good argument, a bad one and none; a switch of pack; an unknown word; Ctrl-C at the prompt and Ctrl-D.

## what must stay so

- Every line that is printed, to the character, and whether it goes to stdout or stderr.
- The prompt appears before search has loaded, and a question waits for what is left.
- The hints show the settings as they are now.
- `:q` and Ctrl-D end with code 0 and write the signals file if one was asked for.
- A download is announced before the prompt.

---

## signal contract

### Emits

- no new tag

### Invariants

- The signals of a build and of a search keep their fields, number and order.

---

## artifact contract

### Files created / modified

- `sagerag/cli/repl.py`, `sagerag/cli/commands.py`, `tests/cli/test_repl.py`

### Content assertions

- No method in `repl.py` is over 40 lines.
- `scripts/raw_strings.py` prints nothing.

### Command exit codes

Run from the root of the working copy, with `PYTHONPATH=$PWD`:

- `/Users/peterlaffey/sagerag/.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0
- `/Users/peterlaffey/sagerag/.venv/bin/lint-imports` returns 0
- `/Users/peterlaffey/sagerag/.venv/bin/ruff check --config ruff-form.toml` and `mypy --strict --ignore-missing-imports` find nothing in the files listed above, other than `PLC0415` for the heavy libraries

---

## observation contract

- Kept by the supervisor after merging: `scripts/saved_outputs.py compare`, the real-pack tests and the whole-book tests.

---

## done criteria

The signatures are those of the skeleton and every check above passes.

---

## outcome (closed 2026-12-31)

`Repl` holds the state, and fifteen words lead to ten methods, the longest 20 lines. The 48 typed cases were written and passed on the old code first.

A fault that was there before is mended in a commit of its own: `:open` or `:top` with a character like a superscript two ended the loop, because Python calls it a digit and cannot read it as a number.

Left as it was: a pack named like a command (`help`, `open`) cannot be switched to.

Rubber Duck Pass: the signals are as before.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: one concept, its test, and the call sites it breaks.
