# Sprint 073 — The manifest links to no copyrighted book

---

```yaml
---
id: 073
status: closed
phase: 6
pass_kind: functional
---
```

---

## scope

`corpus.json` has 12 links to a repository of other people's books. They are copyrighted, and SageRAG does not point to copies of them.

Done when each of the 12 is a `local` source, as the Kleppmann book already is.

---

## prerequisites

- 070

## context_files

- `sdd-kit-3/AGENTS.md`
- `corpus.json`, `sagerag/indexing/corpus.py`, `tests/indexing/test_corpus.py`
- `README.md`, `RUNBOOK-2026-12-10-project-r1.md`

---

## what to do

1. In `corpus.json`, each source whose `url` holds `GunterMueller/Books-3` becomes `{"kind": "local", "reason": "under copyright; supply your own copy"}`. Titles, paths and hashes stay.
2. The Gutenberg texts and Pro Git, which are free to share, keep their links.
3. A test: every `url` source in `corpus.json` is at `www.gutenberg.org` or under `github.com/progit/`.
4. Where the README or the runbook says `fetch` restores all the documents, say that it restores the free ones and checks the rest.

## what must stay so

- `fetch` as a command, and its exit codes.
- The file's indentation and the order of its entries.

---

## signal contract

### Emits

- no new tag

### Invariants

- No signal is touched.

---

## artifact contract

### Files created / modified

- `corpus.json`, `tests/indexing/test_corpus.py`, `README.md`, the runbook

### Content assertions

- `grep -c Books-3 corpus.json` prints 0.
- The manifest still lists 18 documents.

### Command exit codes

Run from the root of the working copy, with `PYTHONPATH=$PWD`:

- `/Users/peterlaffey/sagerag/.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0

---

## observation contract

- Kept by the supervisor after merging: `sagerag fetch` on the working copy finds all 18 present.

---

## done criteria

Every check above passes.

---

## outcome (closed 2027-01-01)

The 12 links are gone from `corpus.json`, and a test keeps every link to Project Gutenberg or Pro Git. `sagerag fetch` finds all 18 documents present.

The card named only the README and the runbook. The help of `fetch`, its docstring and the note in `corpus.json` also said that it restores everything; they were corrected on merging. The links remain in the history of the repository.

Rubber Duck Pass: no signal is touched.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: one concept, its test, and the call sites it breaks.
