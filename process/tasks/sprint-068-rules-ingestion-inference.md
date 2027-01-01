# Sprint 068 — The rules, in ingestion and inference

---

```yaml
---
id: 068
status: closed
phase: 6
pass_kind: functional
---
```

---

## scope

`sagerag/ingestion/`, `sagerag/inference/`, `sagerag/document.py` and `sagerag/exceptions.py` pass ruff's form rules and mypy strict.

Refactoring: Rename; Change Function Declaration; Decompose Conditional.

---

## prerequisites

- 064

## context_files

- `sdd-kit-3/AGENTS.md`
- `process/planning/2026-12-30-restructure/SKELETON-2026-12-31-pass-3.md`
- `process/planning/2026-12-30-restructure/PLAN-2026-12-30-restructure.md`, sections 2 and 3
- `/Users/peterlaffey/Documents/Claude/Projects/Agent Orchestration/standards/python-form.md`, rules 11 to 21
- `ruff-form.toml`
- `sagerag/ingestion/`, `sagerag/inference/`, `sagerag/document.py`, `sagerag/exceptions.py`, and their tests

---

## what to do

1. Give every function its types. A library that ships none is not followed; add it to a `[[tool.mypy.overrides]]` in `pyproject.toml` with `ignore_missing_imports`, and set `strict = true` in `[tool.mypy]`, leaving out `sagerag/vendor`.
2. `NoExtractor` becomes `NoExtractorError`; change its callers.
3. The class `_Dispatcher` in `reader.py` only passes a call along. Replace it by a function that chooses the extractor for a file; keep one `DoclingExtractor` for all the files of a worker, since loading it takes seconds. `default_extractor` still returns an `Extractor`.
4. A broad `except` is narrowed to the errors that can come. Where any can, because the code behind it is a library reading a damaged file, it stays, with `# noqa: BLE001` and the reason.
5. Each heavy import that has to stay inside a function (docling, docling_core, torch, sentence_transformers, transformers, pypdfium2) stays, and its file is named under `[lint.per-file-ignores]` in `ruff-form.toml` with that reason. Any other goes to the top.
6. Constants stand at the top of the file, before the functions; in `passages.py`, `headings.py`, `text.py` and others some stand in the middle.
7. A positional boolean parameter becomes keyword-only.
8. `DoclingExtractor.extract` and `_converter_for`, and `title_paths`, become steps with names where they do more than one job.

## what must stay so

- `import sagerag.cli` loads none of docling, torch, transformers, sentence_transformers.
- A damaged PDF is an error the build reports, and one without bookmarks is not an error.
- Text recognition only for a PDF without text of its own.

---

## signal contract

### Emits

- no new tag

### Invariants

- The signals of a build and of a search keep their fields, number and order.

---

## artifact contract

### Files created / modified

- `sagerag/ingestion/`, `sagerag/inference/`, `sagerag/document.py`, `sagerag/exceptions.py`, `pyproject.toml`, `ruff-form.toml`, their tests, and the callers of what is renamed

### Content assertions

- `ruff check --config ruff-form.toml` and `mypy` find nothing in those folders.
- There is no `_Dispatcher`.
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

Both folders pass ruff's form rules and mypy strict. `title_paths` is a loop of ten lines over a class that holds the open titles. `_Dispatcher` is gone: `default_extractor(path, docling)` chooses the reader of a file, so its signature changed. The builder compared old and new on made-up documents and on 3,000 random inputs.

One line of a test was dropped with the object it tested: that the dispatcher has an `engine` before it is called.

Rubber Duck Pass: no signal changed.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: one concept, its test, and the call sites it breaks.
