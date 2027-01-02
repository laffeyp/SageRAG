# Sprint 074 — Keyword search finds a word in all its forms

---

```yaml
---
id: 074
status: closed
phase: 6
pass_kind: functional
---
```

---

## scope

The keyword index matches only the exact form of a word. In the `pdfs` pack `dependency` misses 524 passages that have only `dependencies`. FTS5 has the Porter stemmer built in.

Done when new packs are indexed with `porter unicode61`, and a pack built before this gets such an index at its next build with no document read or embedded again. Item 1 of the review.

---

## prerequisites

- 071

## context_files

- `sdd-kit-3/AGENTS.md`
- `process/planning/2027-01-01-core-against-best-practice/REVIEW-2027-01-01-core.md`
- `sagerag/packs/schema.py`, `sagerag/packs/store.py`, `sagerag/retrieval/candidates.py`
- `sagerag/indexing/build.py`, for how a pack is opened to be updated
- `tests/packs/test_schema.py`, `tests/packs/test_store.py`, `tests/indexing/test_big_build.py`, `tests/retrieval/test_search.py`

---

## what to do

1. The statement that makes `fts_chunks` is written once, in `schema.py`, with `tokenize='porter unicode61'`. `create_schema` uses it.
2. `PackStore.open_to_update` makes the index again when the pack's own is not stemmed: in one transaction it drops `fts_chunks`, makes it by that statement, and fills it with FTS5's `rebuild` from the text in `chunks`. It tells by reading the table's definition in `sqlite_master`.
3. `SCHEMA_VERSION` stays "4". A new one would have every book read and embedded again.
4. A search opens a pack as it is and writes nothing. An index that is not stemmed is searched as before.
5. The comment over `_STOPWORDS` in `candidates.py` overstates what dropping common words does. BM25 already gives a word found everywhere almost no weight; dropping it makes the query shorter. Say that. The list stays as it is.
6. Tests: a word finds a passage that has only its plural, or its `-ing` form, by `matching`; a pack with the old index gets the new one from a build in which nothing changed, with no text embedded, the same passages and vectors, and FTS5's `integrity-check` passing; opening a pack only to search it leaves its old index as it was; a document replaced or removed after the change is taken out of the stemmed index.

## what must stay so

- `fts_query` and what it returns.
- The weights of the two columns.

---

## signal contract

### Emits

- no new tag

### Invariants

- The signals of a build and of a search keep their fields and order.

---

## artifact contract

### Files created / modified

- `sagerag/packs/`, `sagerag/retrieval/candidates.py`, `tests/`

### Content assertions

- SQL is in `sagerag/packs/store.py` and `schema.py` only.

### Command exit codes

Run from the root of the working copy, with `PYTHONPATH=$PWD`:

- `/Users/peterlaffey/sagerag/.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0
- `/Users/peterlaffey/sagerag/.venv/bin/lint-imports` returns 0
- `/Users/peterlaffey/sagerag/.venv/bin/ruff check sagerag` and `/Users/peterlaffey/sagerag/.venv/bin/mypy sagerag` return 0
- `scripts/raw_strings.py` reports 0

---

## observation contract

- Kept by the supervisor after merging: the six packs are built again with nothing changed, each has the same passages, and the 201 questions are scored before and after.

---

## done criteria

Every check above passes.

---

## outcome (closed 2027-01-02)

Six packs got the stemmed index at their next build, `pdfs` in 3.6 seconds, with no document read. `dependency` now finds 3,586 passages there and found 514 before. Porter also takes it for a form of `depend`, so some of those are about depending and not about dependencies.

Rubber Duck Pass: no signal is touched.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: one concept, its test, and the call sites it breaks.
