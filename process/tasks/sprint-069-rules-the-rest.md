# Sprint 069 — The rules, in the rest of the package

---

```yaml
---
id: 069
status: closed
phase: 6
pass_kind: functional
---
```

---

## scope

The whole package passes ruff's form rules and mypy strict, and the rules move into `pyproject.toml`.

Refactoring: Change Function Declaration; Extract Function.

---

## prerequisites

- 066, 067, 068

## context_files

- `sdd-kit-3/AGENTS.md`
- `process/planning/2026-12-30-restructure/SKELETON-2026-12-31-pass-3.md`
- `process/planning/2026-12-30-restructure/PLAN-2026-12-30-restructure.md`, sections 2 and 3
- `/Users/peterlaffey/Documents/Claude/Projects/Agent Orchestration/standards/python-form.md`, rules 11 to 21
- `ruff-form.toml`, `pyproject.toml`
- `sagerag/cli/`, `sagerag/server/`, `sagerag/packs/`, `sagerag/retrieval/`, `sagerag/indexing/`, `sagerag/signals.py`, and their tests

---

## what to do

1. The same as sprint 068, for these folders.
   The rules hold for the package. Tests and `eval/` scripts are changed only where a change to the package breaks them.
   `sagerag/__init__.py` also exports what a caller of `build_pack` and `retrieve` needs: `BuildSettings`, `BuildTools`, `SearchModels`, `SearchSettings`.
2. `main` in `cli/parser.py` becomes one function for each command's options, called in turn.
3. `ruff-form.toml`'s rules move into `[tool.ruff.lint]` in `pyproject.toml`, with import sorting (`I`), and the file is removed with `git rm`.
4. `tests/test_structure.py` gets a test that runs ruff and one that runs mypy on the package. They skip when the tool is not installed.

## what must stay so

- Every help text, to the character.
- `import sagerag.cli` loads none of docling, torch, transformers, sentence_transformers, mcp.

---

## signal contract

### Emits

- no new tag

### Invariants

- The signals of a build and of a search keep their fields, number and order.

---

## artifact contract

### Files created / modified

- the folders above, `pyproject.toml`, `ruff-form.toml`, `tests/test_structure.py`

### Content assertions

- `ruff check sagerag` and `mypy sagerag` find nothing.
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

The whole package passes `ruff check` with the rules in `pyproject.toml`, and `mypy` in strict form. `tests/test_structure.py` runs both. `main` hands each command's parser to a function of its own; the help of every command is the same to the character, as the builder compared it.

The card was wrong in one place: its last command names `ruff-form.toml`, which its third item removes. The builder ran `ruff check sagerag`, which reads the same rules from `pyproject.toml`.

`huggingface_hub` stays inside its function, though the plan does not list it among the heavy libraries: at the top it added 0.33 s to every command.

After the merge the mypy test failed on the main checkout, with 5 errors in `sagerag/vendor/sdd.py`. The builder's run had `PYTHONPATH` set, as the card told it to, and mypy hides errors in what it finds that way. `pyproject.toml` now tells mypy to pass over the vendored code.

Tests and `eval/` do not meet the rules, so a bare `ruff check` from the root reports 1115 errors. The card covers the package only.

Rubber Duck Pass: no signal was added, and the fields of each are as they were.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: one concept, its test, and the call sites it breaks.
