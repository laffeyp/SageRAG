# Sprint 077 — A title Docling missed is put in from the bookmarks

---

```yaml
---
id: 077
status: closed
phase: 6
pass_kind: functional
---
```

---

## scope

A passage is filed under the headings Docling found. When Docling reads a chapter's title as a table, as plain text, or not at all, no heading stands there, and the chapter's passages stay under the chapter before. The PDF's own bookmarks say where each chapter begins (ISO 32000-1, 12.3.3), and today they are used only when Docling has a heading, a list item or a page header that matches.

Found on 2027-01-02, from the packs: all 2,340 passages of *Introduction to Algorithms* stand under "Preface", because "I Foundations" was missed. Chapter 18 of *Clean Architecture* (page 181) was read as a table, and stands under Chapter 17. Chapter 2 of *Design Patterns* (page 53) was read as three headings, and its 47 passages lack it.

Done when every bookmark with a page has a heading in the document.

---

## prerequisites

- 071

## context_files

- `sdd-kit-3/AGENTS.md`
- `process/planning/2027-01-01-core-against-best-practice/REVIEW-2027-01-01-core.md`
- `sagerag/ingestion/headings.py`, `sagerag/ingestion/passages.py`, `sagerag/ingestion/docling.py`, `sagerag/ingestion/titles.py`
- `tests/ingestion/test_headings.py`, `tests/ingestion/test_passages.py`
- `process/planning/2026-12-28-docling-ingestion/DESIGN-2026-12-28-docling-ingestion.md`
- Docling as installed: `docling/models/stages/heading_hierarchy/heading_hierarchy_model.py`, `docling/utils/pdf_outline.py`, and `insert_heading` in `docling_core/types/doc/document.py`

---

## what to do

1. After `restore`, and before Docling's own step, `BookHeadings` looks at each bookmark that has a title and a page. If no heading or list item on that page matches it, by the same matching and threshold as `restore`, it puts in a heading with the bookmark's title. A heading that is only a piece of the title is not a match when two or more headings on the page are pieces of it. A piece is a heading whose words are a shorter run of the title's, compared with and without the numbering. (Docling scores "Chapter 2" 0.92 against the whole title. Corrected 2027-01-02, from the builder's report.)
2. The heading goes before the first item of the body on that page; when the bookmark has a `y_top`, before the first one that ends below it, since a bookmark may point into the middle of a large title. If the page has no such item, it goes before the first item of a later page, and if there is none, at the end of the body. It never goes above the heading of an earlier bookmark: bookmarks keep their order, whether their headings were there or are put in.
3. Its page is the bookmark's page, so that Docling's matching finds it there and gives it its level from the bookmarks.
4. When a title is put in, a heading on the same page that is only a piece of it ("Chapter 2", "A Case Study:", "Designing a Document Editor") becomes plain text, so that it does not stand under the title as a section of its own. Its words stay.
5. The module's docstring says what this does, as its fourth point.
6. Tests, on documents made in the test as `test_headings.py` makes them: a title read as a table; a title that is nowhere, on a page with no items; a title split over three headings; two bookmarks on one page, of different levels; a bookmark lower on a page than some text, which stays above it; a bookmark that points into the middle of a title read as a table; a section's bookmark with no `y_top` on a page where its chapter's heading already stands; a last bookmark with nothing after it; a page with one heading shorter than its bookmark, which is a match as it is today; and a document whose bookmarks all match, which comes out as it did before.

## what must stay so

- A document with no bookmarks, or whose bookmarks all match, is the same to the character.
- What `restore`, `nest` and `flatten_pictures` do.
- No word of the book is lost.
- With `structure="own"`, nothing changes.

---

## signal contract

### Emits

- no new tag

### Invariants

- The signals of a build and of a search keep their fields and order.

---

## artifact contract

### Files created / modified

- `sagerag/ingestion/headings.py`, `tests/ingestion/`

### Content assertions

- After the step, each bookmark with a page is matched by a heading on it, in every test.

### Command exit codes

Run from the root of the working copy, with `PYTHONPATH=$PWD`:

- `/Users/peterlaffey/sagerag/.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0
- `/Users/peterlaffey/sagerag/.venv/bin/lint-imports` returns 0
- `/Users/peterlaffey/sagerag/.venv/bin/ruff check sagerag` and `/Users/peterlaffey/sagerag/.venv/bin/mypy sagerag` return 0
- `scripts/raw_strings.py` reports 0

---

## observation contract

- Kept by the supervisor after merging: *Clean Architecture*, *Design Patterns* and *Introduction to Algorithms* are read again by Docling, and their passages counted by chapter against the bookmarks.

---

## done criteria

Every check above passes.

---

## outcome (closed 2027-01-02)

Three books were read again with the change: passages under the wrong chapter went from 2,340 to 0, 53 to 0, and 57 to 11 (`process/reports/SPIKE-2027-01-02-chapter-titles.md`). The packs on disk still have the old headings.

**The card was wrong in one place.** By Docling's matching, "Chapter 2" matches the whole title it is a piece of, so a split title would never have been put right. The builder stopped and said so, and the card was corrected.

Rubber Duck Pass: no signal is touched.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: one concept, its test, and the call sites it breaks.
