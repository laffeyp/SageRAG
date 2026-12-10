# Sprint 019 — packaging: an installable `stylerag` command

---

```yaml
---
id: 019
status: closed
phase: 3
pass_kind: bridge
---
```

`pass_kind: bridge` — this sprint integrates the Python packaging toolchain (setuptools / PEP 621 / console-scripts / `importlib.resources`); its proof is that a wheel built from the project installs into a clean interpreter and the command runs from any directory.

---

## scope

Make StyleRAG installable. Today it runs only from the repo root via `python -m stylerag`, because `signals.py` finds the locked vocabulary at the repo root (`_PROJECT_ROOT/signals/0.5.json`). Add a `pyproject.toml` that declares the project, pins its dependencies, and installs a `stylerag` console script; ship the locked vocabulary as package data so the emitter finds it when the tool runs outside the repo; and make `signals.load_vocabulary` fall back to that packaged copy.

One concept: the project installs and runs as a command. No change to build, retrieve, serve, or the vocabulary's content. The only code change is the vocabulary's resolution order, so an installed `stylerag` run from an arbitrary directory loads its contract.

Done when `pip install .` into a fresh virtual environment, from a directory that is not the repo and has no `signals/`, lets `stylerag --help`, `stylerag packs`, and `stylerag fetch --help` run with exit 0 and no `PYTHONPATH` — `stylerag packs` in particular constructs the emitter, so it proves the vocabulary loaded.

---

## prerequisites

- 015–018. The vocabulary is v0.5 (`signals/0.5.json`).

## context_files

- `sdd-kit-3/AGENTS.md`; `TECHNIQUES.md` §2 CLI ("exit codes as the contract").
- `stylerag-productionization-design.md` §1.6 (packaging: `pyproject.toml`, pinned deps, a `stylerag` console script, runs with no `PYTHONPATH`).
- `stylerag/signals.py` — `DEFAULT_VOCABULARY_PATH`, `_PROJECT_ROOT`, `_resolve`, `load_vocabulary`; the resolution to extend.
- `stylerag/cli.py` — `main(argv=None) -> int`, the console-script entry point; subcommands `add`/`build`/`fetch`/`packs`/`inspect`/`serve`.
- `stylerag/vendor/` (the kit lib, already inside the package) and the installed dependency versions: mcp 1.30.0, sentence-transformers 6.3.0, docling 2.156.0, pypdfium2 5.15.2, sqlite-vec 0.1.9, tiktoken 0.14.0 (torch, numpy transitive).
- `BLACKBOARD.md ## Decisions` — the 2026-12-05 `mcp<2` pin and the 2026-12-04 Python 3.11+/`.venv` decision.

---

## signal contract

### Emits

- None new. Packaging adds no runtime behavior and no tag; the vocabulary content is unchanged (34 tags, v0.5).

### Invariants

- No `signals/*.json` content changes. The packaged vocabulary copy is byte-identical to `signals/0.5.json` (a locked file never mutates).

---

## artifact contract

### Files created

- `pyproject.toml` — PEP 621 metadata; `requires-python = ">=3.11"`; dependencies (`mcp>=1,<2`, `sentence-transformers>=5,<7`, `docling>=2,<3`, `pypdfium2>=5,<6`, `sqlite-vec>=0.1,<0.2`, `tiktoken>=0.9`); `[project.scripts] stylerag = "stylerag.cli:main"`; package discovery including `stylerag`, `stylerag.vendor`, `stylerag.vocab`; package-data `stylerag.vocab/*.json`.
- `stylerag/vocab/__init__.py` and `stylerag/vocab/0.5.json` — the locked live vocabulary, shipped with the package (byte-identical to `signals/0.5.json`).
- `tests/test_packaging.py`.

### Files modified

- `stylerag/signals.py` — `_resolve` gains a final fallback: if a vocabulary path resolves at neither the given location nor `_PROJECT_ROOT`, load the packaged copy `stylerag/vocab/<name>` via `importlib.resources`. Dev (repo root present) is unaffected.

### Content assertions

- `pyproject.toml` parses as TOML; `[project].name == "stylerag"`; `[project.scripts].stylerag == "stylerag.cli:main"`; the dependency list contains `mcp>=1,<2`.
- `stylerag/vocab/0.5.json` exists and equals `signals/0.5.json` byte for byte.
- `stylerag/signals.py` references `importlib.resources` in `_resolve`.

### Command exit codes

- `.venv/bin/python -m pytest tests/test_packaging.py -q` returns 0.
- `.venv/bin/python -m pytest -k "not kleppmann and not real_ollama and not through_real"` returns 0.
- In a throwaway venv, from a directory with no `signals/`: `pip install <repo>` then `stylerag packs`, `stylerag --help`, `stylerag fetch --help` each return their expected code (0) with no `PYTHONPATH`.

---

## observation contract

### Deterministic (always runs; no network, no install)

- `stylerag/vocab/0.5.json` is byte-identical to `signals/0.5.json`.
- `load_vocabulary("signals/0.5.json")` returns the 34-tag vocabulary when the repo-root copy exists (dev path unchanged).
- With a path that exists at neither cwd nor `_PROJECT_ROOT`, `_resolve` returns the packaged copy (simulate by resolving `"signals/0.5.json"` after monkeypatching `_PROJECT_ROOT` to an empty temp dir; assert the packaged file is used and `load_vocabulary` still returns 34 tags).

### Real (gated, `through_real`; excluded from the fast run)

- A wheel/sdist installs into a clean venv and `stylerag packs` runs from a non-repo directory with exit 0 (the emitter loads the packaged vocabulary). Run by hand this sprint and the result recorded in the Built entry; a scripted version is the gated test.

---

## done criteria

`pip install .` into a clean venv yields a `stylerag` command that runs `add`/`build`/`fetch`/`packs`/`inspect`/`serve` from any directory with no `PYTHONPATH`, because the locked vocabulary ships with the package and `signals.load_vocabulary` falls back to it. The vocabulary content is unchanged; the fast suite passes.

---

## notes

- Only the vocabulary needs package resolution. `corpus.json`, `registry.json`, `packs/`, and `last_trace.json` are cwd-relative on purpose — a user runs `stylerag` in their own project directory, and those are that project's state, not the tool's.
- A locked vocabulary file never mutates (a new version is a new file), so the packaged `0.5.json` cannot drift from `signals/0.5.json`; the discipline is to copy a newly locked version into `stylerag/vocab/` when it is cut.
- torch and numpy are transitive through sentence-transformers and docling; pinning them directly would fight those packages' own ranges, so they are left to the resolver.
- `mcp` is pinned `<2` per the 2026-12-05 decision (2.x renamed the core classes).

---

## self-review checklist

- [x] Scope is one concept: the project installs and runs as a command; the only code change is vocabulary resolution.
- [x] `context_files` covers the resolver, the CLI entry point, the dependency versions, and the pin decisions.
- [x] Signal contract: emits nothing; vocabulary content untouched.
- [x] Artifact contract is gradable: the TOML keys, the byte-identical packaged vocab, the `importlib.resources` fallback, the pip-install command exit codes.
- [x] Observation contract present: the dev path unchanged, the packaged fallback exercised, and a real install run by hand.
- [x] `pass_kind: bridge` — integrates the packaging toolchain; proven by a real install, not by the file's presence.
