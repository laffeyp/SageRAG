# Sprint 007 — Extractor interface + Docling; the PDF actually ingests

---

```yaml
---
id: 007
status: closed
phase: 1
pass_kind: bridge
---
```

---

## scope

Author `stylerag/extraction.py` — the `Extractor` interface and its adapters — and wire `build_pack` to extract each source into text before chunking, so a PDF (and EPUB/DOCX/HTML) ingests instead of being skipped as binary. `Extractor` is a `Protocol` with an attribute `engine: str` and a call `extract(path) -> ExtractResult`, where `ExtractResult` carries `markdown: str` (the document as Markdown, headings preserved) and the counts `element_count`, `table_count`, `figure_count`. Ship `DoclingExtractor` (default engine `docling`, lazy-imports `docling`, converts PDF/EPUB/DOCX/HTML to Markdown) and `TextExtractor` (engine `text`, reads `.md`/`.txt`/code directly), plus `default_extractor()` that dispatches by file extension and raises `NoExtractor` for an unhandled extension. Then rewire `build.py`: per file, read+hash, call the extractor, emit `SOURCE_EXTRACTED`, chunk the returned Markdown with the existing `chunk_document(..., markdown=True)`, embed, write. A file whose extension has no extractor is `SOURCE_SKIPPED reason=no_extractor`; an extractor that raises is `SOURCE_SKIPPED reason=extractor_error`. Done when `stylerag build` ingests the Kleppmann *Designing Data-Intensive Applications* PDF at the repo root into a real pack — `SOURCE_EXTRACTED` with `element_count` in the hundreds, many chunks, a `pack.db` queryable by FTS and vector — proven by an integration test (skip if `docling` or Ollama is absent), while the deterministic stub build still passes over the Markdown fixtures.

This sprint does text and tables (Docling's Markdown includes tables). Figure captioning (`FIGURE_CAPTIONED`/`Captioner`), OCR (`OCR_RAN`), and page/section provenance on chunks are the next sprint; `SOURCE_EXTRACTED` still reports the real `figure_count` from Docling.

---

## prerequisites

- Sprints 0, 001–006; vocabulary v0.2 locked (`signals/0.2.json`).

---

## context_files

- `sdd-kit-3/AGENTS.md` (read in full).
- `stylerag-spec-round-2.md` §1 (the `Extractor` interface, Docling default, the ingestion pipeline), §2 (the rewired build pipeline).
- `signals/0.2.json` (the `extract` category; `SOURCE_EXTRACTED`, the widened `SOURCE_SKIPPED.reason`; the `Extractor` operator; the `SOURCE_READ → SOURCE_EXTRACTED → SOURCE_CHUNKED` flow).
- `stylerag/build.py` (the pipeline to rewire), `stylerag/chunking.py` (`chunk_document(text, *, target_tokens, overlap, markdown)` — reused unchanged), `stylerag/embedding.py`, `stylerag/signals.py`.
- `WORKING_AGREEMENT.md` (the `.venv` interpreter; the canonical home registry row for `extraction.py`; the Observation/e2e harness — tests run on real backends present, skip when absent).
- `BLACKBOARD.md ## Decisions` (the 2026-12-05 restart; Docling the MIT default; Marker ruled out).

The builder may read more of the kit but need not.

---

## signal contract

### Emits

- `SOURCE_EXTRACTED` (`rel_path`, `engine`, `element_count`, `table_count`, `figure_count`) — after a source is extracted.
- The existing build-run tags from `build.py` transitively; `SOURCE_SKIPPED` now carries `reason ∈ {no_extractor, extractor_error, decode_error, binary_detected}`.

### Consumes

- `signals/0.2.json` via the emitter; `stylerag.chunking`, `stylerag.embedding`, `stylerag.schema`.

### Invariants

- The per-file flow is `SOURCE_READ → SOURCE_EXTRACTED → SOURCE_CHUNKED`, or `SOURCE_SKIPPED` (after READ for `no_extractor`, after EXTRACTED attempt for `extractor_error`), or `SOURCE_UNCHANGED`. Every emitted tag is in `signals/0.2.json`.
- `DoclingExtractor` lazy-imports `docling`; `stylerag/extraction.py` imports without `docling` installed (the text path works without it).
- `signals/0.1.json` and `signals/0.2.json` are not modified.

---

## artifact contract

### Files created

- `stylerag/extraction.py`
- `tests/test_extraction.py`

### Files modified

- `stylerag/build.py` — `build_pack(*, pack_name, pack_type, source_dir, pack_path, emit, embedder, extractor=None)`; default `extractor = default_extractor()`. Per file: read+hash; `result = extractor.extract(path)`; emit `SOURCE_EXTRACTED(rel_path, engine=result.engine, element_count, table_count, figure_count)`; `chunks = chunk_document(result.markdown, target_tokens=…, markdown=True)`; emit `SOURCE_CHUNKED`; embed; write. `NoExtractor` → `SOURCE_SKIPPED reason=no_extractor`; any other extractor exception → `SOURCE_SKIPPED reason=extractor_error`. Remove the old null-byte/`decode` branch as the primary path (a `TextExtractor` that gets non-UTF-8 raises → `extractor_error`; a bytes file with no extension match → `no_extractor`).
- `tests/test_build_e2e.py` — pass the default extractor (or leave it defaulting); the `blob.bin` assertion becomes `reason=no_extractor`; add a `SOURCE_EXTRACTED` assertion for the Markdown fixtures.

### Content assertions

- `stylerag/extraction.py` defines `Extractor` (Protocol: `engine`, `extract`), `ExtractResult` (`markdown`, `element_count`, `table_count`, `figure_count`), `DoclingExtractor`, `TextExtractor`, `default_extractor()`, and `NoExtractor`.
- `grep -rn "docling" stylerag/extraction.py` shows the import is inside `DoclingExtractor` (lazy), not at module top.
- `build.py` no longer decides ingestion by a null-byte test; it dispatches to an `Extractor`.

### Command exit codes

- `.venv/bin/python -m pytest tests/test_extraction.py -v` returns 0 (Docling/real-PDF tests skip if `docling` is not installed).
- `.venv/bin/python -m pytest` returns 0 (sprints 001–006 still pass, with the `blob.bin` reason updated).

---

## observation contract

`pass_kind: bridge` on a real engine. The proof is that the real book ingests.

### Driving steps (integration; skip if `docling` import fails or Ollama is unreachable)

- Install `docling` into `.venv` (`pip install docling`). First run downloads Docling's layout models.
- Register and build the Kleppmann PDF: copy `Martin-Kleppmann---Designing-Data-Intensive-Applications_-O'Reilly-Media-(2017).pdf` into a tmp source dir, then `build_pack(pack_name="ddia", pack_type="knowledge", source_dir=<tmp>, pack_path=<tmp>/packs/ddia.knowledge/pack.db, emit=em.emit, embedder=OllamaEmbedder("embeddinggemma-2:latest"))` (the default extractor routes `.pdf` to `DoclingExtractor`).

### Expected behaviour

- `SOURCE_EXTRACTED` fires for the PDF with `engine="docling"` and `element_count` in the hundreds (a 600-page book).
- `SOURCE_CHUNKED` fires with `chunk_count` well above 100; no `SOURCE_SKIPPED` for the PDF.
- `pack.db` has that many `chunks` and one `vec_chunks` vector each; an FTS5 `MATCH` for a term that is in the book (e.g. `replication` or `partitioning`) returns chunks whose text contains it.
- `BUILD_COMPLETE` exit_code 0 (the PDF is the only source; nothing skipped).

### Deterministic path (always runs)

- Over the Markdown fixtures with `TextExtractor` and the stub embedder, `SOURCE_EXTRACTED(engine="text")` fires and the build trace is unchanged in shape from sprint 004; `blob.bin` now yields `SOURCE_SKIPPED reason=no_extractor`.

---

## done criteria

`stylerag/extraction.py` provides the `Extractor` interface with a Docling adapter and a text adapter; `build_pack` extracts before chunking; the Kleppmann PDF ingests into a real pack with hundreds of chunks retrievable by FTS and vector (integration test, skip-if-absent); the deterministic stub build still passes with `SOURCE_EXTRACTED` firing and `blob.bin` skipped as `no_extractor`; the full suite passes.

---

## notes

- Docling: `from docling.document_converter import DocumentConverter; md = DocumentConverter().convert(path).document.export_to_markdown()`. Confirm the real API against the installed version before relying on it (this is the bridge mapping; record it in `WORKING_AGREEMENT.md`). Get `element_count`/`table_count`/`figure_count` from the converted document's structure; if a count is not readily available, derive it (e.g. count Markdown table blocks) and note how.
- `DoclingExtractor` is heavy (it pulls `torch` and downloads models). Do not install it in the deterministic path; the text path and the stub build must work without `docling`. The integration test installs and uses it.
- Reuse `chunk_document` unchanged by feeding it Docling's Markdown with `markdown=True`. Page/section provenance beyond Markdown headings is the next sprint; do not add `page`/`kind` columns here.
- Do not author the `Captioner`, figure storage, OCR wiring, the retrieval path, or the server here. One concept: extract-then-chunk, so the book ingests.

---

## self-review checklist

- [x] Scope is concrete and bounded: `extraction.py` + the `build.py` rewire, one concept (extract then chunk), proven by the real PDF ingesting.
- [x] `context_files` covers the round-2 spec, v0.2 vocab, and the files rewired.
- [x] Signal contract: `SOURCE_EXTRACTED` and the widened `SOURCE_SKIPPED.reason` are in `signals/0.2.json`; the flow matches the v0.2 transitions.
- [x] Artifact contract is gradable: the interface surface, the lazy-import grep, the build rewire; commands run under `.venv`; Docling tests skip cleanly.
- [x] Observation contract: the Kleppmann PDF ingests into a real pack on this machine; the deterministic path stays green.
- [x] Sprint sweet spot: one new module + the build rewire; figures/OCR/provenance explicitly deferred.
