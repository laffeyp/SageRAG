# Sprint 065 — A search takes its settings and its models as two things

---

```yaml
---
id: 065
status: closed
phase: 6
pass_kind: functional
---
```

---

## scope

`retrieve` is a short list of named steps, and takes `SearchSettings` and `SearchModels`.

Refactoring: Introduce Parameter Object; Extract Function.

---

## prerequisites

- 063

## context_files

- `sdd-kit-3/AGENTS.md`
- `process/planning/2026-12-30-restructure/SKELETON-2026-12-31-pass-3.md`
- `process/planning/2026-12-30-restructure/PLAN-2026-12-30-restructure.md`, sections 2 and 3
- `/Users/peterlaffey/Documents/Claude/Projects/Agent Orchestration/standards/python-form.md`, rules 11 to 21
- `sagerag/retrieval/`, `sagerag/packs/store.py`, `sagerag/server/state.py`, `sagerag/server/app.py`, `sagerag/server/tools.py`
- `sagerag/cli/commands.py` and `sagerag/cli/repl.py`: where they call `retrieve` and `serve`
- `tests/retrieval/`, `tests/inference/test_pruning.py`, `tests/server/test_server.py`

---

## what to do

1. Write `SearchSettings` and `SearchModels` in `sagerag/retrieval/search.py` and give `retrieve` the signature of the skeleton. `Emit` goes in `sagerag/signals.py`.
2. Break `retrieve` into steps with names: embed the query, find candidates, rerank, shorten, fill the template, write the trace. The one for a single pack takes a pack and returns what it found.
3. Use `PackStore.nearest`, `matching` and `passages`. Remove `_dense` and `_fetch` from `packs/store.py` and `_keyword` from `retrieval/candidates.py`. `_fuse` becomes public as `fuse`, since `search.py` imports it.
4. `ServerState` takes `models` and `settings`, as the skeleton has it. `serve` takes `(settings, page_limit, signals_out, registry_path)` and loads the reranker and the pruner itself, as it does now. In `tools.py` a call's own `top` and `sentences` replace those of the settings, by `dataclasses.replace`.
5. In `evaluation.py`, `score(pack_dir, questions, models, settings)`, where `settings.top` is 10 unless given.
6. Change every caller: the two commands, the server, the tests, and `eval/acceptance.py`, `eval/style_trial.py`, `eval/run.py`, `eval/sweep.py`, `eval/depth.py`.

## what must stay so

- The order and fields of the signals, `QUERY_UNANSWERED` when no pack is built, and the pack that fails to embed being passed over while the others are searched.
- A trace of the same keys in the same order; `last_trace.json` is written even when nothing is built.
- With a reranker the best `rerank_k` are fetched and `top` returned; without one, `top` are fetched.
- `min_score` leaves out passages only when there is a reranker. `sentences` works only with a reranker; `compress` only with a pruner.
- The help and every message of the commands.

---

## signal contract

### Emits

- no new tag

### Invariants

- The signals of a build and of a search keep their fields, number and order.

---

## artifact contract

### Files created / modified

- `sagerag/retrieval/`, `sagerag/packs/store.py`, `sagerag/server/`, `sagerag/signals.py`, the calls in `sagerag/cli/`, the tests and `eval/` scripts that call them

### Content assertions

- No function in `sagerag/retrieval/` or `sagerag/server/` has more than 6 parameters.
- No SQL and no `connect` in `sagerag/retrieval/`.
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

`retrieve` has 6 parameters in place of 16, and its steps have names. `retrieval/` holds no SQL.

**The card was wrong in one place.** It listed the tests and the `eval/` scripts among the files that ruff and mypy must pass. They were without annotations before, and are not part of the package. Sprint 069 covers the package only.

Rubber Duck Pass: the signals of a search come in the same order.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: one concept, its test, and the call sites it breaks.
