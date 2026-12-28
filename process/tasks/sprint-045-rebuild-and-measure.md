# Sprint 045 — rebuild the five packs and measure

---

```yaml
---
id: 045
status: closed
phase: 5
pass_kind: observation
---
```

---

## scope

Rebuild the five packs and score them on the held-out questions beside the old packs. Ask the plain-words question that ranked Lazy Load fourth.

---

## prerequisites

- 044

## context_files

- `process/planning/2026-12-27-lookup-and-reading-on/DESIGN-2026-12-27-lookup.md`
- `eval/run.py`, `eval/metrics.json`

---

## signal contract

### Emits

- the build_run tags

### Invariants

- The old packs stay on disk.

---

## artifact contract

### Files created / modified

- `eval/metrics.json`, `BLACKBOARD.md`

### Content assertions

- Recall for old and new packs is recorded side by side.

### Command exit codes

- `.venv/bin/python -m pytest -m through_real -q` returns 0.

---

## observation contract

- Lazy Load's rank for "only go and get the rest of the data when somebody actually asks for it" is recorded, whatever it is.

---

## done criteria

The effect of the pack changes is a number.

---

## outcome (closed 2026-12-28)

Percentage of questions where the results contained the question's answer phrase, word for word. A right answer in other words counts as a miss, so this compares two packs and does not say how often the answer is good.

| Pack | Results checked | Old pack | New pack |
|---|---|---|---|
| `sw-arch` (176 questions) | first 5 | 41% | 45% |
| `sw-arch` (176 questions) | first 10 | 53% | 59% |
| `writing-focus` (25 questions) | first 5 | 64% | 60% |
| `writing-focus` (25 questions) | first 10 | 72% | 76% |

The right book is in the top 5 for 0.989 of the `sw-arch` questions (0.977 before) and 0.96 of `writing-focus` (the same).

Lazy Load, for "only go and get the rest of the data when somebody actually asks for it", is fourth, as it was.

Ten of the 201 held-out answers are not the books' text: eight are quoted from model-written captions, two from contents pages. The new packs cannot return them. The questions are left as they are; `eval/check_questions.py` names them and fails until they are replaced.

Rubber Duck Pass, over the five build traces: each opens with `BUILD_STARTED` and closes with `BUILD_COMPLETE` at exit 0; every source read is extracted and chunked once; none is skipped. `FIGURE_UNCAPTIONED(captions_off)` fires for every figure, the drift noted in sprint 040. No other anomaly.

## notes

- A worse number is recorded as such.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: the design's file list, plus the tests and call sites the change breaks.
