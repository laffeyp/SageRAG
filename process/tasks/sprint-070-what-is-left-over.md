# Sprint 070 — What is left over

---

```yaml
---
id: 070
status: closed
phase: 6
pass_kind: functional
---
```

---

## scope

The fourth pass: what nothing uses is removed, and what only the tests use goes to the tests.

Refactoring: Remove Dead Code; Move Function.

---

## prerequisites

- 069

## context_files

- `sdd-kit-3/AGENTS.md`
- `process/planning/2026-12-30-restructure/SKELETON-2026-12-31-pass-3.md`
- `process/planning/2026-12-30-restructure/PLAN-2026-12-30-restructure.md`, sections 2 and 3
- `/Users/peterlaffey/Documents/Claude/Projects/Agent Orchestration/standards/python-form.md`, rules 11 to 21
- `sagerag/inference/pruning.py`, `sagerag/inference/captioning.py`, `tests/inference/`, `tests/support/`, `tests/test_packaging.py`, `sagerag/vocab/`

---

## what to do

1. Remove `prune_text` from `sagerag/inference/pruning.py`, with the constants and functions only it uses, and its own tests. `split_sentences` and `cap_sentences` are used and stay, with their tests. The module's docstring keeps what it says of why a plain threshold is not used.
2. `StubCaptioner` goes to `tests/support/`, in a file named for what it holds.
3. `sagerag/vocab/0.5.json` and `0.6.json` are not loaded by anything; the originals are in `signals/`. Remove the two copies with `git rm`.
4. Remove `scripts/compare_with_target.py`, which compares with a target that has been passed.
5. Look for more: a name defined in `sagerag/` that nothing in `sagerag/`, `tests/` or `eval/` uses; a parameter no caller gives and no function reads; a comment that speaks of something no longer there. Remove what is dead, and list it in the report. Leave `assert_signal` and `assert_no_signal` in `signals.py`.

## what must stay so

- Nothing a command, a tool or a build does.

---

## signal contract

### Emits

- no new tag

### Invariants

- The signals of a build and of a search keep their fields, number and order.

---

## artifact contract

### Files created / modified

- `sagerag/inference/`, `sagerag/vocab/`, `scripts/`, `tests/`

### Content assertions

- `grep -rn prune_text sagerag tests` finds nothing.
- `scripts/raw_strings.py` prints nothing.

### Command exit codes

Run from the root of the working copy, with `PYTHONPATH=$PWD`:

- `/Users/peterlaffey/sagerag/.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0
- `/Users/peterlaffey/sagerag/.venv/bin/lint-imports` returns 0
- `/Users/peterlaffey/sagerag/.venv/bin/ruff check sagerag` and `/Users/peterlaffey/sagerag/.venv/bin/mypy sagerag` return 0

---

## observation contract

- Kept by the supervisor after merging: `scripts/saved_outputs.py compare`, the real-pack tests and the whole-book tests.

---

## done criteria

The signatures are those of the skeleton and every check above passes.

---

## outcome (closed 2026-12-31)

`prune_text`, two old copies of the vocabulary and `scripts/compare_with_target.py` are gone. `StubCaptioner` is in `tests/support/stub_captioner.py`. Seven files had comments that named things no longer there. The search for more dead names and parameters found none that could go.

The quick tests went from 329 to 325: the four that went tested `prune_text`.

Left in place, and read by nothing in the repository: `model` and `adapter` on the reranker and the sentence pruner, which a caller can reach; `Tag.OCR_RAN`, which the vocabulary holds.

Rubber Duck Pass: no signal was added or removed.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: one concept, its test, and the call sites it breaks.
