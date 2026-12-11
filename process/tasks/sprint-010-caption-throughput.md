# Sprint 010 — captioning throughput: bound the per-figure stall, measure the cost

---

```yaml
---
id: 010
status: closed
phase: 1
pass_kind: functional
---
```

---

## scope

Fix the captioning time risk the figure runs surfaced. The real exposure is not steady-state speed — a warm build captioned 89 figures in ~123s (~1.3s each) — it is `OllamaVLMCaptioner`'s 600s per-figure timeout: one stuck generation stalls a whole build for ten minutes. Lower the default caption timeout to a bounded value (90s), and confirm that a caption timeout or error becomes a `FIGURE_UNCAPTIONED` and the build continues (the figure is kept, never dropped, never a hang). Measure the real per-figure caption time on the Kleppmann book and record it, so the "bottleneck" is a number, not a guess. Settle, on the measurement, whether to parallelize captioning — and do not add concurrency unless the number shows it would help against a single local Ollama instance. Done when a slow/stuck captioner cannot stall a build beyond the timeout (proven deterministically), the default timeout is 90s, and the measured warm per-figure time is recorded in `BLACKBOARD.md`.

---

## prerequisites

- Sprints 0, 001–009; vocabulary v0.3 locked.

---

## context_files

- `sdd-kit-3/AGENTS.md` (read in full).
- `stylerag/captioning.py` (the `OllamaVLMCaptioner` timeout), `stylerag/build.py` (the figure-caption loop that already catches exceptions into `FIGURE_UNCAPTIONED`).
- `signals/0.3.json` (the `FIGURE_UNCAPTIONED` tag and its payload).
- `WORKING_AGREEMENT.md` (the `.venv` interpreter; the Ollama caption bridge note).
- `BLACKBOARD.md ## Decisions` and `## Drift watchlist` (the captioning-cost drift entry and the 2026-12-05 "fix these now" user mandate).

The builder may read more of the kit but need not.

---

## signal contract

### Emits

- No new tags. A caption timeout now surfaces as the existing `FIGURE_UNCAPTIONED(reason="caption_failed: ...timeout...")` with the figure kept.

### Consumes

- `signals/0.3.json` via the emitter.

### Invariants

- A single caption call cannot block a build longer than the timeout; on timeout the build emits `FIGURE_UNCAPTIONED` and proceeds to the next figure.
- No change to which figures are stored; a timed-out figure is still stored with its image and nearby caption (as any uncaptioned figure is).
- The vocabulary is not modified.

---

## artifact contract

### Files modified

- `stylerag/captioning.py` — `OllamaVLMCaptioner` default `timeout` lowered from 600.0 to 90.0 (configurable via the constructor and, if easy, an env var `STYLERAG_CAPTION_TIMEOUT`). Record the choice in the module docstring.
- `tests/test_captioning.py` — a deterministic test that a captioner which raises a timeout-like error makes the build emit `FIGURE_UNCAPTIONED` and complete with `exit_code` reflecting the (otherwise clean) build, the figure still stored; assert the build does not hang (the stub raises immediately, so this verifies the continue-on-failure path, which a real timeout takes).

### Content assertions

- `OllamaVLMCaptioner`'s default timeout is 90.0 (grep).
- The build's caption path catches the timeout and emits `FIGURE_UNCAPTIONED` (already implemented; the test proves it for a timeout-class exception).

### Command exit codes

- `.venv/bin/python -m pytest tests/test_captioning.py -v -k "not kleppmann"` returns 0.
- `.venv/bin/python -m pytest -k "not kleppmann and not real_ollama and not through_real"` returns 0 (fast subset; the slow Docling/VLM integration tests are exercised separately).

### Measurement (recorded, not asserted)

- Time a real Kleppmann caption build (or a sample of N figures) and compute the mean per-figure caption time warm; record the number and the N in `BLACKBOARD.md`. If the build was already measured in the sprint-009 run (123s / 89 figures), that figure may be cited with its source.

---

## observation contract

### Deterministic (always runs)

- A `SlowCaptioner` whose `__call__` raises a `TimeoutError` (or `socket.timeout`) on the first figure: the build emits `FIGURE_UNCAPTIONED` with a `reason` naming the timeout, keeps the figure's image and row, captions nothing, and `build_pack` returns normally (no hang). A second figure with a working stub is still captioned — one figure's failure does not abort the rest.

### Measurement

- Record the warm per-figure caption time from a real run; state whether it justifies parallelism. Default decision: do not parallelize — a single local Ollama instance serializes generations, so concurrent requests queue; record this reasoning unless a measurement shows otherwise.

---

## done criteria

The per-figure caption timeout is 90s (bounded), a stuck or failing caption yields `FIGURE_UNCAPTIONED` and the build continues without stalling, the warm per-figure caption time is measured and recorded, and the parallelize-or-not decision is settled on that number. The suite passes.

---

## notes

- The build already wraps the caption call in `try/except Exception → FIGURE_UNCAPTIONED`; this sprint bounds the timeout and proves the continue-on-failure path for a timeout-class exception. If the except clause does not already catch `socket.timeout`/`TimeoutError`, widen it.
- Do not parallelize captioning on a hunch. If you measure and believe concurrency helps, record the measurement and the Ollama `OLLAMA_NUM_PARALLEL` assumption; otherwise state plainly that serial is correct for one local instance.
- Do not touch the retrieval path, the server, OCR, or provenance. One concept: bound and measure captioning.

---

## self-review checklist

- [x] Scope is one concept: bound the per-figure caption stall and measure the real cost.
- [x] `context_files` covers the captioner, the build caption loop, and the drift/mandate.
- [x] Signal contract: no new tags; a timeout is an existing `FIGURE_UNCAPTIONED`.
- [x] Artifact contract is gradable: the 90s default grep, the timeout-continue test, the fast subset exit code.
- [x] Observation contract: a stuck caption cannot hang the build, proven deterministically; the cost measured and recorded.
- [x] Sprint sweet spot: `captioning.py` one-line default + the build except-clause check + a test; one concept; parallelism deliberately not added without a number.
