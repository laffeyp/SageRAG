# StyleRAG — build spec, round 2

*Round 2 supersedes `stylerag-spec.md` on one axis: document ingestion. Round 1 ingested only UTF-8 `.txt`/`.md`/code and skipped a PDF as binary, which fails the product's purpose — a user's books arrive as PDF and EPUB. Round 2 designs ingestion from the format inward, around a best-in-class, publicly available extraction engine. Everything round 1 settled that is not about ingestion — the signal vocabulary, the `Embedder` interface, retrieval, the MCP server — carries forward unchanged and is summarized here, not re-derived. Per the project's no-deletions discipline, round 1 stays on disk as the audit trail.*

---

StyleRAG is a build step plus an MCP server. The build step turns a folder of the user's **documents** — PDF, EPUB, DOCX, HTML, Markdown, plain text, and code — into a pack: a SQLite database of chunks, their embeddings, a keyword index, and the figures extracted from those documents. The server runs over stdio and answers retrieval requests from any MCP tool-using client (the `claude` CLI, a tool-using model served by Ollama, a local codex, Claude Code). The runtime server embeds the query and never generates. The build step calls an embedding model for every chunk, a vision model for every figure, and (style packs only) a generator for the style profile; each sits behind an interface with a swappable adapter.

Stack: Python 3.11+. Storage in SQLite with `sqlite-vec` for vectors and FTS5 for keyword search. MCP via the `mcp` Python SDK. Document extraction through the `Extractor` interface, default engine **Docling** (IBM, MIT-licensed). Embedding through the `Embedder` interface, default model **Qwen3-Embedding**. Generation (figure captions, style profile) through the `Generator` interface. No backend is a hard dependency.

---

## 1. The ingestion pipeline (the round-2 core)

A document is not text. A PDF of a book has a reading order, headings, paragraphs, tables, figures, page numbers, and sometimes scanned pages with no text layer at all. Ingestion is the stage that turns that into retrievable, cited units. It is a stage of named steps, each a best-in-class public tool, not a single `read_text()`.

### 1.1 The `Extractor` interface

```
extract(path) -> Document
```

`Document` is a typed, ordered list of **elements**, each carrying provenance:

- `heading` (text, level, section-path)
- `paragraph` (text, section-path, page)
- `table` (Markdown/HTML serialization, section-path, page)
- `figure` (image bytes, page, bbox, nearby caption text)
- `code` / `list` / `quote` (text, section-path, page)

Per-format extractors sit behind this interface. The default engine is **Docling**, which covers PDF, DOCX, HTML, and EPUB with layout-aware structure, table structure, figure regions, and OCR — one tool for the formats books arrive in. Plain `.txt`/`.md`/code keep a direct reader (no engine needed). The engine is recorded per pack in `pack.json` (`ingestion.engine`), so a pack knows how it was built, exactly as `embedding.adapter` records the embedder.

Format → extractor:

| Format | Extractor | Engine / library |
|---|---|---|
| `.pdf` | `DoclingExtractor` | Docling (layout, tables, figures, OCR) |
| `.epub` | `DoclingExtractor` | Docling (or `ebooklib` + BeautifulSoup fallback) |
| `.docx` | `DoclingExtractor` | Docling |
| `.html` `.htm` | `DoclingExtractor` | Docling |
| `.md` `.txt` code | `TextExtractor` | direct UTF-8 read + the §3 chunker |

Why Docling as the default, settled on the 2026 benchmarks: MIT license (commercial-safe, unlike Marker's `cc-by-nc-sa` model weights), runs locally (local-first), and one engine handles every bookish format with layout, tables, figures, and OCR. MinerU is kept as an optional higher-accuracy adapter for GPU hosts; Marker is excluded by its non-commercial weights.

### 1.2 Tables

A table is serialized to a Markdown table and emitted as its own chunk (or appended to the section it sits in, if small), so it embeds and retrieves as text and survives into the model's context as a table, not as mangled prose. Provenance (page, section) is kept.

### 1.3 Figures and diagrams

A figure — a chart, a diagram, a photo — is not readable as text, so it is made readable:

1. The extractor yields the figure's image, page, bounding box, and any nearby caption (caption-anchored, per the GEMS-RAG pattern).
2. A **vision model** (the `Generator` interface's captioner adapter — a local Qwen-VL on Ollama by default, or a configured VLM) is given the cropped image plus the caption and surrounding text, and produces a prose description of what the figure shows.
3. That description is stored as a chunk, embedded like any other, and linked to the stored image (page, bbox). The diagram becomes retrievable by its content; the image is kept for display.

A pack built without an available captioner stores the figure and its caption text but emits a `FIGURE_UNCAPTIONED` incident, rather than silently dropping the figure.

### 1.4 Scanned pages (OCR)

A page with no text layer (a scan) yields no text from layout extraction. Docling's OCR (Tesseract or RapidOCR) runs when a page's text yield is near zero. OCR is a per-document fallback, not the default path; whether it ran is recorded.

### 1.5 Provenance

Every chunk carries where it came from: source file, page (for paged formats), and section path. Retrieval results cite it, so a user can find the passage in the book. This is why ingestion keeps structure rather than flattening to a string.

---

## 2. Build step (CLI)

```
stylerag add <type> <dir> --name <name>   register a source dir (writes an entry; no build)
stylerag build [<name>]                   build all registered packs, or one by name
stylerag packs                            list packs: name, type, chunk count, built_at
stylerag inspect last                     print the last retrieve trace
```

Exit codes: `0` success; `1` unrecoverable (dir missing, embedding backend unreachable); `2` partial (built, some source files or figures skipped).

### build pipeline, per source file

1. **Read bytes.** Compute sha256. Unchanged hash skips re-ingest.
2. **Extract** (see §1) via the format's `Extractor` → a `Document` of typed elements with provenance. A format with no extractor, or an extractor failure, is a `SOURCE_SKIPPED` with a typed reason (no longer a blanket "binary").
3. **Caption figures** (see §1.3) via the vision `Generator`.
4. **Chunk** (see §3) over the elements — not over a raw string.
5. **Embed** every chunk (including table chunks and figure-caption chunks) via the `Embedder`.
6. **Write** `sources`, `chunks` (with page/section/kind provenance), `vec_chunks`, `fts_chunks`, and `figures` (image + bbox + caption).
7. **Style packs:** generate `profile.md` into `meta.style_profile`.
8. Write `pack.json` and `build_report.json`.

---

## 3. Chunking

Token count uses `tiktoken` `cl100k_base`. Chunking runs over the `Document`'s elements, not a flat string: it packs consecutive paragraphs within a section up to `target_tokens` (800 knowledge, 300 style; overlap 0.15), keeps a table or a figure-caption as its own unit, and never merges across a section or a figure boundary. Headings become the `section` path. The round-1 `heading_aware` rules (sentence-split an oversized paragraph; hard-window an oversized sentence) carry forward as the within-element rule.

---

## 4. Embedding

Unchanged from round 1: the `Embedder` interface, default model **Qwen3-Embedding**, batched at 64, adapter swappable (in-process `sentence-transformers` default; Ollama; remote). The query path embeds with the model that built the pack.

---

## 5. Retrieval

Unchanged from round 1: per pack, dense (`sqlite-vec` KNN, `dense_k` 30) + keyword (FTS5 `bm25`, `keyword_k` 30), fused by RRF (`rrf_k` 60), top `top_m` 8; a `KNOWLEDGE_CONTEXT` block and a separate `STYLE_CONTEXT` block; the trace written to `last_trace.json`. New: a retrieved chunk cites its provenance (file, page, section), and a retrieved figure-caption names its figure so a client can request the image.

---

## 6. Style profile

Unchanged from round 1: generated once after chunking through the `Generator` interface, stored under `meta.style_profile` and `profile.md`.

---

## 7. MCP server

Unchanged from round 1: one stdio server, `tools/list` + `tools/call` for `retrieve`, resources per pack. Callable by any MCP tool-using client. The runtime server embeds the query; it does not generate.

New resource: a retrieved figure can be fetched by a client via a `stylerag://pack/<name>/figure/<id>` resource (the stored image), so a multimodal client can see the diagram the caption described.

---

## 8. pack.db — tables (round-2 additions)

Round 1's `sources`, `chunks`, `vec_chunks`, `fts_chunks`, `meta` carry forward. `chunks` gains provenance columns: `page INTEGER`, `kind TEXT` (paragraph | table | figure_caption | code), already has `section`. New table:

```sql
CREATE TABLE figures (
  id          INTEGER PRIMARY KEY,
  source_id   INTEGER NOT NULL REFERENCES sources(id),
  page        INTEGER,
  bbox        TEXT,            -- x,y,w,h on the page
  caption     TEXT,            -- extractor's nearby caption, if any
  image_path  TEXT NOT NULL,   -- stored image file within the pack dir
  chunk_id    INTEGER REFERENCES chunks(id)   -- the caption chunk, if captioned
);
```

`pack.json` gains an `ingestion` block: `{ "engine": "docling", "ocr": true|false, "captioner": {"adapter": ..., "model": ...} }`.

---

## 9. MVP boundary (round 2)

v1 ingestion is real: PDF and EPUB first (the formats books come in), then DOCX and HTML, through the `Extractor` interface with Docling as the default engine; tables serialized; figures captioned by a vision model and stored; scanned pages OCR'd; provenance recorded. Plus everything round 1 built that stands: the schema, the signal spine, the chunker (now element-aware), the `Embedder` interface with Qwen3-Embedding, `build_pack`, and the `add`/`build` CLI.

Done when `stylerag build` ingests the Kleppmann *Designing Data-Intensive Applications* PDF at the repo root into a pack — its text chunked with page/section provenance, its tables as Markdown chunks, its diagrams captioned and retrievable — and a `retrieve` returns a grounded passage that cites its page.

Follow-on, same machinery: the `knowledge`/`style` prompts and session state; MinerU as a GPU accuracy adapter; `.mobi` and more formats each as an `Extractor`.

---

## What round 2 changes, in one line

Round 1 could not read a book. Round 2 reads the book — text, tables, and diagrams — through one best-in-class public engine behind a swappable `Extractor` interface, and remembers where every chunk came from.
