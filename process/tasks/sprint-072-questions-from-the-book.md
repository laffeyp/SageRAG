# Sprint 072 — The test questions are answered by the book's own words

---

```yaml
---
id: 072
status: closed
phase: 6
pass_kind: functional
---
```

---

## scope

Ten of the 201 test questions have an answer phrase that no passage of their book holds, so they count as missed however good the search is. `eval/build_questions.py` took its phrases from the pack's passages when 1,564 of the 6,244 in `sw-arch` were captions written by a vision model; nine of the ten are not in the book. The tenth is a line of a table of contents. `eval/check_questions.py` finds all ten, and nothing runs it.

Done when a phrase is fixed when it is written, every phrase is in its book, and no score is worked out from questions that fail the check.

---

## prerequisites

- 070

## context_files

- `sdd-kit-3/AGENTS.md`
- `eval/build_questions.py`, `eval/check_questions.py`, `eval/run.py`, `eval/sweep.py`, `eval/depth.py`
- `eval/questions-sw-arch.json`, `eval/questions-writing-focus.json`
- `sagerag/retrieval/evaluation.py`, `tests/retrieval/test_evaluation.py`
- `process/tasks/sprint-022-grow-held-out-set.md`

---

## what to do

1. In `build_questions.py` every entry carries its phrase word for word. `derive` and `raw_chunks` go: they looked a term up in whatever the pack held that day. Each entry that had a term gets the phrase the question file holds for it now, other than those below. Make this change with a script that reads the two files, not by hand. The script opens no pack any more.
2. These ten phrases are replaced. Each was taken from the book's text, before any search was run. The number is the place in the file's list, from 0.

   `questions-sw-arch.json`
   - 17: `Define a family of algorithms, encapsulate each one, and make them interchangeable` (p. 335)
   - 38: `it may elect to move the message to a Dead Letter Channel` (p. 122)
   - 48: `determine the list of desired recipients, and forward the message to all channels` (p. 226)
   - 50: `a unique identifier that indicates which request message this reply is for` (p. 154)
   - 54: `Ensures that each object gets loaded only once by keeping every loaded object in a map` (p. 196)
   - 108: `encapsulates object creation by letting subclasses decide what objects to create` (p. 169)
   - 115: `is the separation of concerns among components` (p. 8)
   - 129: `Define a protocol that gives access to your subsystem as a set of SERVICES` (p. 329)
   - 146: `A Point-to-Point Channel ensures that only one receiver consumes any given message` (p. 111)

   `questions-writing-focus.json`
   - 23: `16. Keep related words together.`
3. `check_questions.py` gets a function that returns the faults as a list, which its `main` prints. It reads only the book's own words: a passage of kind `figure_caption` does not count.
4. Every script in `eval/` that scores these files calls it first and stops with exit code 1, printing the faults, if there are any. No model is loaded before that.
5. Tests, on a small pack made in the test: a phrase that is in the book passes; one that is only in a figure caption is a fault; one that is nowhere is a fault; one that is in its own question is a fault.

## what must stay so

- Every question, its order, its document, and the other 191 phrases, to the character.
- How a score is worked out.

---

## signal contract

### Emits

- no new tag

### Invariants

- No signal is touched.

---

## artifact contract

### Files created / modified

- `eval/`, `tests/retrieval/`

### Content assertions

- Running `eval/build_questions.py` gives the two question files as committed, byte for byte.
- `git diff` of the two question files shows ten changed lines.

### Command exit codes

Run from the root of the working copy, with `PYTHONPATH=$PWD`:

- `/Users/peterlaffey/sagerag/.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0
- `/Users/peterlaffey/sagerag/.venv/bin/python eval/check_questions.py` returns 0 (it needs the packs)

---

## observation contract

- Kept by the supervisor after merging: `eval/run.py`, and its `eval/metrics.json` committed. The 191 other ranks are compared with those before.

---

## done criteria

Every check above passes.

---

## outcome (closed 2027-01-01)

Every phrase is in its book, and `eval/run.py`, `sweep.py` and `depth.py` stop before loading a model when one is not.

The set was scored again on 2027-01-01, with nothing else changed. The other 191 questions kept their ranks.

| Answer passage in the first five, reranked | Before | Now |
|---|---|---|
| `sw-arch` | 47% | 50% |
| `writing-focus` | 60% | 64% |

The gain is in the measure, not in the search.

**The card was wrong in one place.** It said all ten counted as missed. Eight did. Two, 17 and 115, had been found, because a score counts the phrase in any book of the pack and another book holds the old wording. Question 17 went from rank 2 to rank 10; 108 is still not found.

Rubber Duck Pass: no signal is touched.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: one concept, its test, and the call sites it breaks.
