# Sprint 064 — Dividing a document is ingestion's work

---

```yaml
---
id: 064
status: closed
phase: 6
pass_kind: functional
---
```

---

## scope

The passages of a document are made in `ingestion/`, not in the middle of a build.

Refactoring: Extract Function; Move Function.

---

## prerequisites

- 062

## context_files

- `sdd-kit-3/AGENTS.md`
- `process/planning/2026-12-30-restructure/SKELETON-2026-12-31-pass-3.md`
- `process/planning/2026-12-30-restructure/PLAN-2026-12-30-restructure.md`, sections 2 and 3
- `/Users/peterlaffey/Documents/Claude/Projects/Agent Orchestration/standards/python-form.md`, rules 11 to 21
- `sagerag/indexing/build.py`, `sagerag/ingestion/passages.py`, `sagerag/ingestion/titles.py`, `sagerag/ingestion/chunking.py`, `sagerag/ingestion/text.py`, `sagerag/document.py`, `sagerag/inference/embedding.py`
- `tests/ingestion/`, `tests/packs/test_pages.py`

---

## what to do

1. Move `ChunkTokenizer` from `sagerag/inference/embedding.py` to `sagerag/document.py`; `embedding.py` imports it.
2. Write `Divided` and `divide` in `sagerag/ingestion/passages.py`, as the skeleton has them. The code is in `build_pack` in `sagerag/indexing/build.py`, from `chunks = (` to the end of the list `passages = [`, with `parts` and `dropped`. Break it into steps with names.
3. `build_pack` calls `divide` in its place. Change nothing else in `build_pack`.
4. `_is_front_or_back`, `_page_start` and `_table_offset` in `sagerag/ingestion/titles.py` are then used only inside `ingestion`.
5. Write `tests/ingestion/test_passages.py` for `divide`: a document Docling cut keeps its passages and places a caption under the last heading at or before its page; a paged document without passages gets its headings from the title path and its pages from the page map; contents pages and a back index are left out and counted; a text file is given numbered parts, and a short one is given none; tables come last.

## what must stay so

- The order of the passages: those Docling cut, then the chunks, then the captions, then the tables.
- A passage gets a part number only when the source has more than one part.
- `left_out` is the chunks dropped, plus the tables dropped, plus the document's own `left_out`.
- A chunk of a source with a page map takes its headings from the title path; one without keeps its own.

---

## signal contract

### Emits

- no new tag

### Invariants

- The signals of a build and of a search keep their fields, number and order.

---

## artifact contract

### Files created / modified

- `sagerag/ingestion/passages.py`, `sagerag/document.py`, `sagerag/inference/embedding.py`, `sagerag/indexing/build.py`, `tests/ingestion/test_passages.py`

### Content assertions

- `build.py` no longer imports from `sagerag.ingestion.titles` or `sagerag.ingestion.chunking`, except `CL100K`.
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

`divide` and eight named steps stand in `ingestion/passages.py`; `build_pack` is 55 lines shorter. Six new tests.

**The card was wrong in one place.** It asked that ruff and mypy find nothing in `build.py`, and also that nothing else in `build_pack` be changed. The builder left the findings and said so. They belong to sprint 066.

Rubber Duck Pass: `SOURCE_CHUNKED` carries the same two counts.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: one concept, its test, and the call sites it breaks.
