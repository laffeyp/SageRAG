# Sprint 075 — Text files are cut without overlap, and only Markdown has headings

---

```yaml
---
id: 075
status: pending
phase: 6
pass_kind: functional
---
```

---

## scope

Two faults in how a text file is cut. Passages overlap by 15%, which Docling's passages never did, though `pack.json` says so of every pack; there is no good evidence for it. And every text file is read as Markdown, so a comment in a Python or shell file, `# open the file first`, becomes a section title and leaves the text.

Done when neither happens. Items 2, 4 and 5 of the review.

---

## prerequisites

- 071

## context_files

- `sdd-kit-3/AGENTS.md`
- `process/planning/2027-01-01-core-against-best-practice/REVIEW-2027-01-01-core.md`
- `sagerag/ingestion/chunking.py`, `sagerag/ingestion/passages.py`, `sagerag/ingestion/text.py`, `sagerag/document.py`
- `sagerag/indexing/build.py`, `sagerag/packs/registry.py`, `sagerag/cli/parser.py`
- `tests/ingestion/`, `tests/indexing/test_content_profiles.py`, `tests/indexing/test_build_e2e.py`, `tests/indexing/test_incremental_build.py`

---

## what to do

1. Overlap goes, with all the code that is only for it: in `chunking.py` the parameter, `_overlap_start` and the docstring's paragraph; in `passages.py` the parameter; in `build.py` the field of `Budget`. With one field left, `Budget` goes too, and `PROFILES` maps a profile to its number of tokens.
2. `pack.json` of a new build has no `overlap`. `PackInfo` still reads the one in an older pack.
3. `ExtractResult` says whether its text has Markdown headings. True for what Docling gives and for a `.md` file; false for every other text file. `_cut_chunks` passes it to `chunk_document` as `markdown`.
4. A pack built before this holds text files cut the old way, and their hashes have not changed. When `pack.json` records an `overlap` greater than 0, a build in place reads its text files again (`TEXT_SUFFIXES`), and leaves everything Docling read alone. Once built, `pack.json` has no `overlap`, so this happens once.
5. The help of `--profile` says that `code` only makes passages smaller and does not cut at functions. The help of `--compress` says that the pruner's maker recommends 0.3. The comment over `PROFILES` says what the numbers are: a ceiling, since headings cut first; sizes from 256 to 1,024 tokens did about equally well in published tests; 200 for code has no such source.
6. Tests: consecutive passages of a section do not share text, and together hold all of it; a `#` comment in a `.py` file stays in its passage's text and makes no section; a `.md` file keeps its headings; a pack whose `pack.json` records an overlap has its text file read again and a document that is not a text file left alone, and the build after that reads neither. Tests that were about overlap itself go.

## what must stay so

- What Docling reads and cuts, to the character.
- The three sizes, 400, 700 and 200.
- `--profile` and its choices.

---

## signal contract

### Emits

- no new tag

### Invariants

- The signals of a build and of a search keep their fields and order.

---

## artifact contract

### Files created / modified

- `sagerag/ingestion/`, `sagerag/document.py`, `sagerag/indexing/build.py`, `sagerag/packs/registry.py`, `sagerag/cli/parser.py`, `tests/`

### Content assertions

- `grep -rn overlap sagerag` finds only the reading of an older `pack.json` and the rule of item 4.

### Command exit codes

Run from the root of the working copy, with `PYTHONPATH=$PWD`:

- `/Users/peterlaffey/sagerag/.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0
- `/Users/peterlaffey/sagerag/.venv/bin/lint-imports` returns 0
- `/Users/peterlaffey/sagerag/.venv/bin/ruff check sagerag` and `/Users/peterlaffey/sagerag/.venv/bin/mypy sagerag` return 0
- `scripts/raw_strings.py` reports 0

---

## observation contract

- Kept by the supervisor after merging: `writing` and `writing-focus` are built again; the PDF packs are not read again; the questions are scored.

---

## done criteria

Every check above passes.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: one concept, its test, and the call sites it breaks.
