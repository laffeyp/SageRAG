# Sprint 002 — signal spine (emitter, strict validation, JSONL sink, assert helpers)

---

```yaml
---
id: 002
status: closed
phase: 1
pass_kind: architecture
---
```

---

## scope

Author `stylerag/signals.py`, the sole home for the project's signal machinery (per `WORKING_AGREEMENT.md` canonical home registry). It loads the locked vocabulary `signals/0.1.json` into a `SignalEmitter` from the kit's reference library, enforces the project's **strict** validator-extras posture (a payload field not in a tag's `payload` or `optional_payload` raises, not only a missing required field), writes a run's captured signals to JSONL (the `--signals-out` sink the CLI will later drive), and exposes the `assert_signal` / `assert_no_signal` test primitives every behaviour sprint and the `N.INT` end-to-end tests will use. The kit's `lib/sdd.py` is vendored verbatim into the project so the shipped package does not import from the kit folder. Done when `tests/test_signals.py` shows, against the real locked vocabulary: a known tag with a valid payload emits; an unknown tag raises; a missing required field raises; an extra field raises (strict); the JSONL sink round-trips; and `assert_signal`/`assert_no_signal` pass and fail correctly. This module emits no vocabulary tags itself.

---

## prerequisites

- Sprint 0 (vocabulary lock) and Sprint 001 (schema). `signals/0.1.json` is locked at v0.1.

---

## context_files

The builder reads these before authoring:

- `sdd-kit-3/AGENTS.md` (the working agreement — read in full).
- `sdd-kit-3/lib/sdd.py` (the reference library to vendor and build on — read in full; note its `SignalVocabulary.validate` checks only for missing required fields, not extras).
- `signals/0.1.json` (the locked vocabulary this module loads — note each tag carries `payload`, `optional_payload`, and `field_types`).
- `sdd-kit-3/example/src/wordcount/__main__.py` (the `_load_vocabulary` pattern) and `sdd-kit-3/example/tests/test_scanner.py` (the `SignalCapture`/snapshot test pattern).
- `WORKING_AGREEMENT.md` (strict validator-extras posture; the `.venv` interpreter; the Observation and end-to-end test harness section).
- `BLACKBOARD.md ## Decisions` (strict posture; the signal-sink and interpreter decisions).

The builder may read more of the kit but need not.

---

## signal contract

### Emits

None. The signal spine is the machinery that emits tags for other code; it fires no vocabulary tag of its own. The Signal Report's `signal_trace` is empty. (The tests emit real tags to exercise the emitter; that is test behaviour, not this module emitting in production.)

### Consumes

- `signals/0.1.json` (loaded into the vocabulary).
- `sdd-kit-3/lib/sdd.py` (vendored).

### Invariants

- The emitter validates every emit against `signals/0.1.json`: an unknown tag raises; a missing required payload field raises; an extra field not in `payload` or `optional_payload` raises (strict posture, `WORKING_AGREEMENT.md`).
- `signals/0.1.json` is not modified.
- The vendored copy of `sdd.py` is byte-for-byte the kit's `lib/sdd.py` (a copy, not an edit); project additions (strict extras, JSONL dump, assert helpers) live in `stylerag/signals.py`, not in the vendored file.

---

## artifact contract

### Files created

- `stylerag/vendor/__init__.py` (empty marker) and `stylerag/vendor/sdd.py` (verbatim copy of `sdd-kit-3/lib/sdd.py`, with a one-line header comment naming its origin and that it is a vendored copy — the header is the only difference; the code is unchanged).
- `stylerag/signals.py`
- `tests/test_signals.py`

### Files modified

- None.

### Content assertions

- `stylerag/signals.py` defines `load_vocabulary(path="signals/0.1.json")`, `new_emitter()`, `dump_jsonl(emitter, path)`, `assert_signal(source, tag, **partial)`, and `assert_no_signal(source, tag)`.
- `stylerag/signals.py` enforces strict extras: emitting a tag with a payload field not listed in that tag's `payload` or `optional_payload` raises `ValueError`.
- `stylerag/vendor/sdd.py` differs from `sdd-kit-3/lib/sdd.py` only by an added header comment (verify with a diff that ignores the header, or confirm the class/function bodies are identical).
- `tests/test_signals.py` loads the real `signals/0.1.json` (not a toy vocabulary) and exercises the five behaviours in the scope.

### Command exit codes

- `.venv/bin/python -m pytest tests/test_signals.py -v` returns 0.
- `.venv/bin/python -m pytest` returns 0 (sprint 001's tests still pass).

---

## observation contract

`pass_kind: architecture`, but the module has real validation behaviour; the proof is that validation and capture work against the locked vocabulary.

### Input fixtures

- The real locked vocabulary `signals/0.1.json`.
- A fresh emitter per test.

### Expected behaviour

- `emit("BUILD_STARTED", pack_name="demo", pack_type="knowledge", vocab_version="0.1")` succeeds and the signal appears in the snapshot with its category `build`.
- `emit("NOT_A_TAG")` raises `ValueError`.
- `emit("BUILD_STARTED", pack_name="demo")` (missing `pack_type`, `vocab_version`) raises `ValueError`.
- `emit("BUILD_STARTED", pack_name="demo", pack_type="knowledge", vocab_version="0.1", bogus=1)` raises `ValueError` (strict extras).
- `dump_jsonl` writes one JSON object per emitted signal; each line parses, and the tags read back match what was emitted.
- `assert_signal(emitter, "BUILD_STARTED", pack_type="knowledge")` passes; `assert_signal(emitter, "BUILD_COMPLETE")` fails; `assert_no_signal(emitter, "BUILD_COMPLETE")` passes.

### Expected log substrings / signals

Not applicable (no production emission; no logging).

---

## done criteria

`stylerag/signals.py` loads the locked vocabulary, emits with strict validation, dumps a run's trace to JSONL, and provides `assert_signal`/`assert_no_signal`, all proven against the real `signals/0.1.json` by `tests/test_signals.py`; the kit's `lib/sdd.py` is vendored verbatim; both test files pass under the `.venv` interpreter.

---

## notes

- Vendoring (agent-resolved, settled by the supervisor): copy `sdd-kit-3/lib/sdd.py` into `stylerag/vendor/sdd.py` verbatim so the shipped `stylerag` package has no import dependency on the kit directory, which would not ship. Hard rule 1 (never edit foundations) is untouched — `lib/sdd.py` is the reference library, not under `foundations/`, and the copy is unedited. Record the copy in the Signal Report.
- Strict extras is a project addition: the kit's `SignalVocabulary.validate` checks only for missing required fields. Implement the extra-field rejection in `stylerag/signals.py` (wrap or extend the vocabulary/emitter), reading each tag's `payload` + `optional_payload` from `signals/0.1.json`. Do not edit the vendored `sdd.py` to do it.
- `assert_signal(source, tag, **partial)` accepts either a `SignalEmitter` or its snapshot list; it asserts some captured signal has the tag and that every key in `partial` matches that signal's payload. `assert_no_signal` asserts no captured signal has the tag.
- `dump_jsonl` is the sink function; the `--signals-out` CLI flag that calls it is the CLI sprint's concern, not this one.
- Do not author the CLI, build pipeline, chunker, embedder, retrieval, or server here. One concept: the signal spine (hard rule 6). The vendored copy is a mechanical copy, not authored logic.

---

## self-review checklist

- [x] Scope is concrete and bounded: one authored module plus its test (and a verbatim vendored copy), one concept (the signal spine), verifiable by five named validation/capture behaviours.
- [x] `context_files` covers what the builder must read, including the kit lib it vendors and the strict-posture decision.
- [x] Signal contract's `Emits` is empty and that is correct (the spine fires no production tag).
- [x] Artifact contract is gradable: the five behaviours are concrete; the commands are runnable under `.venv`.
- [x] Observation contract present: validation and capture exercised against the real locked vocabulary.
- [x] Sprint sweet spot honored: `signals.py` + `test_signals.py` authored, one concept; the vendored `sdd.py` is a copy.
