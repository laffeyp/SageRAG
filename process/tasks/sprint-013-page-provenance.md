# Sprint 013 — page provenance: a retrieved passage cites its page

---

```yaml
---
id: 013
status: closed
phase: 2
pass_kind: functional
---
```

---

## scope

Carry the page number from the document through to every chunk, so a retrieved passage cites its page (round-2 spec §8 acceptance: "a `retrieve` returns a grounded passage that cites its page"). Today `DoclingExtractor` flattens a PDF with `export_to_markdown()`, discarding the per-item page numbers Docling holds, and the pure string chunker has no page concept; `chunks` has no `page` column. This sprint adds `page` to `chunks`, has the extractor emit a character-offset→page map over the exact text the chunker consumes, maps each text chunk's start offset to its page in `build_pack`, takes a figure-caption chunk's page from its `_FigureRec`, and surfaces page in retrieval and the context-block citation.

The pure string chunker (`stylerag/chunking.py`) is NOT rewritten — it stays a pure function over a string and char offsets (the sprint-003 decision holds). Page is attached in `build_pack` from the extractor's offset→page map, not inside the chunker. The round-2 §3 element-aware chunker stays deferred; page provenance does not require it.

No vocabulary change: the locked `Chunk` entity in `signals/0.4.json` already lists `page`, and no signal payload carries a per-chunk page. Done when the Kleppmann PDF builds with a plausible page on every text chunk, a `retrieve` of a known term returns the chunk with its correct page and the `KNOWLEDGE_CONTEXT` block cites `p.<n>`, a text-format source (`.md`/`.txt`) yields `page = NULL`, and the full suite passes.

---

## prerequisites

- Sprints 0, 001–012; vocabulary v0.4 locked. Style is shelved (2026-12-05 user decision) — do not touch the style path beyond what the shared code requires.

---

## context_files

- `sdd-kit-3/AGENTS.md` (read in full).
- `stylerag-spec-round-2.md` §1.5 (provenance: every chunk carries source, page, section), §1.1 (the element model with page), §2 step 6 (chunks with page/section/kind), §5 (a retrieved chunk cites file, page, section), §8 (the acceptance line).
- `stylerag/extraction.py` (the `DoclingExtractor.extract` that calls `export_to_markdown`; `ExtractResult`; `FigureData.page`), `stylerag/chunking.py` (the pure string chunker — read the module docstring; do not change its algorithm), `stylerag/build.py` (`_Item`, `_handle_figures` where `_FigureRec.page` is known, the chunk loop at ~179–187, and the chunk-row writer), `stylerag/schema.py` (`chunks` table), `stylerag/retrieval.py` (`_fetch`, the row shape, `last_trace.json`), `stylerag/blocks.py` (the `[n] <rel_path> > <section>` citation line).
- `signals/0.4.json` — the `Chunk` entity (already lists `page`); confirm no signal payload needs page.
- `WORKING_AGREEMENT.md` — the `.venv` interpreter; the Docling bridge note (extend it with the page-map method); the canonical homes.
- `BLACKBOARD.md ## Decisions` — the sprint-003 pure-chunker decision, the 2026-12-05 phase-2 page-gap drift entry, the style-shelved decision.

The builder may read more of the kit but need not.

---

## signal contract

### Emits

- No new tags, no payload change. The build and retrieve traces are unchanged. `page` is a `chunks` column and a block-citation detail, not a signal payload.

### Invariants

- The vocabulary is not modified. `signals/0.1.json`…`0.4.json` unchanged.
- A chunk that spans a page break takes the page of its `char_start` (the page the passage begins on). Record this rule.
- A text-format source (`TextExtractor`) has no pages: those chunks get `page = NULL`.

---

## artifact contract

### Files modified

- `stylerag/schema.py` — add `page INTEGER` to the `chunks` table (nullable). Put it next to `section`/`kind`.
- `stylerag/extraction.py` — `DoclingExtractor.extract` builds the chunkable text by iterating the Docling document's items in reading order, appending each item's Markdown serialization, and recording a page map: a list of `(char_offset, page_no)` breakpoints into that text (page of a char = the last breakpoint at or before it). `ExtractResult` gains `page_map: list[tuple[int, int]] | None` (None for `TextExtractor`). The assembled text must keep ATX `#` headings and Markdown tables so the chunker's section detection and behavior hold — verify the assembly chunks equivalently to `export_to_markdown` (same headings, comparable chunk_count) on the real book; if Docling exposes page provenance more directly in 2.156.0, that is acceptable so long as the offset→page map is exact. `FigureData.page` already exists.
- `stylerag/build.py` — `_Item` gains `page: int | None = None`. After `chunk_document`, set each text chunk's `page` from `result.page_map` at its `char_start` (None when `page_map` is None); a figure-caption `_Item`'s `page` is its `_FigureRec.page`. The chunk-row writer writes the `page` column.
- `stylerag/retrieval.py` — `_fetch` selects `c.page`; each returned row carries `page`; include `page` in the row dicts and (optionally) in `last_trace.json`'s returned entries.
- `stylerag/blocks.py` — the knowledge citation line cites page when present: `[n] <rel_path> p.<page> > <section>` (and `[n] <rel_path> > <section>` when `page` is None). Record the exact format in the module docstring.

### Content assertions

- `schema.py`'s `chunks` DDL contains `page`.
- `extraction.py` produces `ExtractResult.page_map`; `build.py` writes a non-null `page` for Docling-sourced text chunks and `NULL` for `TextExtractor` chunks.
- `blocks.py` emits `p.<n>` in a knowledge citation when the row has a page.
- No new tag in any `signals/*.json` (file set and 33-tag count unchanged).

### Command exit codes

- `.venv/bin/python -m pytest tests/test_build_e2e.py tests/test_retrieval.py -v` returns 0.
- `.venv/bin/python -m pytest -k "not kleppmann and not real_ollama and not through_real"` returns 0.
- The Kleppmann page test (below) runs to completion and passes (it is `through_real`, deselected from the fast run).

---

## observation contract

### Deterministic (always runs; no network, no Docling)

- A stub extractor returns assembled text plus a hand-built `page_map` (e.g. offset 0→page 4, offset 120→page 5). Build with a `StubEmbedder`. Assert: the text chunk starting before offset 120 has `page=4` and one starting at/after 120 has `page=5`; a figure-caption chunk carries its `_FigureRec.page`; the `chunks` rows hold these pages. Then `retrieve` a query and assert the returned row carries `page` and the `KNOWLEDGE_CONTEXT` block cites `p.4`/`p.5`. A `TextExtractor`-style build (no `page_map`) yields `page=NULL` and the block omits `p.`.

### Integration (the real book; mark `through_real`, skip if Docling absent) — run to completion

- Build the Kleppmann PDF (`ddia.pdf`) with a no-op/stub captioner (captioning is not under test; this keeps the build to Docling-extract time, ~2–3 min). Assert: every text chunk has a non-null `page` in `[1, N]` where N is the page count; sections are still sane (non-empty section paths appear, as before); the chunk_count is in the same ballpark as the pre-change build (not an order of magnitude off — if it is, the item assembly broke chunking: diagnose, do not paper over). Then `retrieve` a query for a term that sits on a known page and assert the returned chunk's `page` matches the book and the block cites it. Report the build's `elapsed_seconds`.

---

## done criteria

Every Docling-sourced text chunk carries its page; a figure-caption chunk carries its figure's page; a text-format chunk's page is NULL; `retrieve` returns the page and the `KNOWLEDGE_CONTEXT` block cites `p.<n>`; the Kleppmann build verifies a known passage's page is correct and its sections survived the item-assembly change. No new vocabulary. The suite passes.

---

## notes

- Do not change the chunker's algorithm. It stays a pure function over `(text, char offsets)`; page is attached in `build_pack` from the offset→page map. If item-by-item assembly changes the text the chunker sees, the risk is section detection and chunk boundaries — verify on the real book and report any material shift.
- The page of a chunk is the page of its first character. A chunk packed across a page break cites the page it starts on.
- Do not build the style-profile path, prompts, session state, resources, or an element-aware chunker. One concept: page provenance on chunks, end to end.
- `test_extraction.py`'s Kleppmann test and the figure counts must still pass; the page-map assembly must not change figure handling.

---

## self-review checklist

- [x] Scope is one concept: carry page from the document to the chunk and cite it.
- [x] `context_files` covers the extractor, the pure chunker, the build writer, the schema, retrieval, blocks, and the page-gap drift entry.
- [x] Signal contract: no new tags, no payload change; the `Chunk` entity already lists `page`.
- [x] Artifact contract is gradable: the `page` column, the offset→page map, the write, the `p.<n>` citation, the no-new-tag check, the exit codes.
- [x] Observation contract: deterministic page mapping with a stub, and the real Kleppmann book verifying a correct page and surviving sections.
- [x] The pure chunker is explicitly not rewritten; the assembly risk is named and must be verified on the real book.
- [x] Sprint sweet spot: one concept across the pipeline, with the real work in `extraction.py` and small edits elsewhere.
