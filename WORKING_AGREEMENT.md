# WORKING_AGREEMENT.md — SageRAG

*Per-project overrides and additions on top of `sdd-kit-3/AGENTS.md`. AGENTS.md is the methodology and wins on conflict; this file augments it. Per `sdd-kit-3/templates/WORKING_AGREEMENT.md`.*

---

## Project identity

- **Project name:** SageRAG
- **Project type:** Python package shipping a CLI (`sagerag`) and an MCP stdio server
- **Project classes:** CLI, LLM-integration, backend/data-pipeline (no UI) — agent-resolved 2026-12-04, see `BLACKBOARD.md ## Decisions`
- **Primary language(s):** Python 3.11+
- **Primary build commands:** `python -m pytest` (once tests exist); `python -m sagerag --help` as a smoke check
- **Adopted SDD kit version:** sdd-kit-3

---

## Project scope

> SageRAG is a build step plus an MCP stdio server. The build step turns a registered folder of text into a pack: a `pack.db` (SQLite with `sqlite-vec` for vectors and FTS5 for keyword search) plus `pack.json`. A pack is text and has no type. The server answers a `retrieve` tool over stdio: every pack is searched by the query, and its passages are filled into a template, the user's own or the default commentary template. The runtime server never calls a generation model. Retrieval is inspectable via `last_trace.json`. See the 2026-12-27 reshape entry in `BLACKBOARD.md`, which supersedes the 2026-12-04 knowledge/style split.

---

## Canonical home registry

*Per hard rule 7. Provisional at the founding act; rows firm up as types stabilize. Consult before authoring; do not open a second home for a listed type.*

| Type / module | Canonical home (planned) |
|---|---|
| Signal vocabulary wiring (`SignalVocabulary` from `lib/sdd.py`) | `sagerag/signals.py` |
| `pack.db` schema DDL (sources, chunks, vec_chunks, fts_chunks, meta) | `sagerag/schema.py` |
| Pack location on disk (`pack_dir`, old and new layout) | `sagerag/pack.py` (sprint 035); `pack.json` is written in `sagerag/build.py` |
| `Extractor` interface + adapters; default engine Docling (MIT), optional MinerU (GPU); per-format extractors, OCR fallback; page provenance (`ExtractResult.page_map`, `page_at`, sprint 013) | `sagerag/extraction.py` |
| `Captioner` — vision-model figure captioning behind a Generator adapter (local Qwen-VL via Ollama default) | `sagerag/captioning.py` |
| `heading_aware` chunker over Document elements + token counting (`tiktoken` cl100k_base) | `sagerag/chunking.py` |
| `Embedder` interface + adapters; default model Qwen3-Embedding, default adapter in-process (`sentence-transformers`), Ollama/remote optional | `sagerag/embedding.py` |
| Build pipeline (read, extract, chunk, embed, write, build_report.json) | `sagerag/build.py` |
| Retrieval (dense, keyword, RRF fuse, fetch; `fts_query` escaping; `last_trace.json` writer) | `sagerag/retrieval.py` (registered sprint 011) |
| How a PDF is divided and titled | Docling, through `sagerag/extraction.py` (`docling_passages`) and `sagerag/docling_headings.py` (sprint 046) |
| The earlier rules for the same, used with `--structure own` | `sagerag/titles.py` (sprints 039–040) |
| What to look at in a book before a build | `sagerag/checking.py` (sprint 048) |
| Reading back: a pack's documents, one page of a document | `sagerag/reading.py` (sprint 042) |
| Presentation: template loading and filling, the default template | `sagerag/blocks.py`, `sagerag/templates/commentary.txt` (sprint 032) |
| Retrieve trace read (`sagerag inspect last`); the trace writer lives in `retrieval.py` until a reader needs a shared module | `sagerag/trace.py` (planned) |
| MCP stdio server (tools, prompts, resources, the page limit) | `sagerag/server.py` (registered sprint 012; `python -m sagerag.server` or `sagerag serve`) |
| Terminal output: passages, tables, pager, spinner, errors | `sagerag/display.py` (sprint 036) |
| CLI (`add`, `remove`, `build`, `packs`, `fetch`, `inspect`, `query`, `open`, `repl`, `serve`) | `sagerag/cli.py` |

The layout is a plan drawn from the spec, not a commitment; a sprint that needs a different split settles it on the grounds, adds the row, and records an agent-resolved decision.

---

## External SDK bridge mappings

*Per technique #46 / hard rule 32. SageRAG imports four external surfaces; each needs a bridge-mapping entry reverse-engineered from installed source or official docs BEFORE the sprint that authors against it. `sqlite-vec` and FTS5 are filled (sprint 001); the rest are filled by the `pass_kind: bridge` sprint for each, which writes its mapping first.*

- **`mcp` Python SDK** — the stdio server, `tools/list`, `tools/call`, `resources/*`. Bridge mapping VERIFIED 2026-12-05 (sprint 012) against `mcp` 1.30.0 (pinned `<2`; do not move to 2.x without a new bridge pass) by reading the installed source and driving a real client. Server: the 1.x low-level API only, `from mcp.server import Server`, `@server.list_tools()` and `@server.call_tool()`, `server.create_initialization_options()`, `from mcp.server.stdio import stdio_server`, `async with stdio_server() as (read, write): await server.run(read, write, init_options)`; not `FastMCP`/`MCPServer`. Handlers: `list_tools` returns `list[types.Tool]`; `call_tool(name, arguments)` returns `list[types.TextContent]`; an exception in it becomes a result with `isError=True`. Gotcha: before validating a `tools/call` the SDK re-invokes `server.request_handlers[types.ListToolsRequest]` with `req=None` to refresh its tool cache, so a signal emitted inside the `list_tools` function would fire on every call; `TOOLS_LISTED` is emitted in a wrapper around that handler that skips `req=None`. Handlers can be driven in-process through `server.request_handlers[types.CallToolRequest](req)` (returns a `ServerResult`; `.root` is the `CallToolResult`). Prompts and resources (sprint 044, verified against 1.30.0 with a real client): `@server.list_resources()` returns `list[types.Resource]`; `@server.read_resource()` receives an `AnyUrl` and returns an iterable of `mcp.server.lowlevel.helper_types.ReadResourceContents(content, mime_type)`; `@server.list_prompts()` returns `list[types.Prompt]`; `@server.get_prompt()` receives `(name, arguments)` and returns `types.GetPromptResult`. An exception in the last two reaches the client as a protocol error. `Server(name, instructions=...)` sends usage text at initialize. Tool arguments are checked against `inputSchema` before the handler runs; a `packs` enum is not used, because a pack built later would be refused by the cached schema. Client: `mcp.client.session.ClientSession`, `mcp.client.stdio.stdio_client(StdioServerParameters(command, args, env, cwd))`. stdout is the protocol stream: nothing else prints to it; signals go to the `--signals-out` JSONL sink (written at shutdown, after `SERVER_STOPPED`); logs go to stderr. The server reads `registry.json` and `packs/` relative to the process cwd. Owner `sagerag/server.py`.
- **`sqlite-vec`** — bridge mapping VERIFIED 2026-12-04 (sprint 001) by running code against `sqlite-vec` 0.1.9 (`vec_version()` = `v0.1.9`) on SQLite 3.53.4, Python 3.12.14.
  - **Environment gate:** the loader needs `sqlite3.Connection.enable_load_extension`. The python.org macOS build (`/usr/local/bin/python3`, 3.13) and `/usr/bin/python3` (3.9.6) lack it (`hasattr` is False). Homebrew builds (`/opt/homebrew/bin/python3.11`, `3.12`, `3.14`) have it. The project venv is `.venv/`, created from `/opt/homebrew/bin/python3.12`; run tests as `.venv/bin/python -m pytest`.
  - **Install:** `pip install sqlite-vec`. Module `sqlite_vec`.
  - **Load into a connection:** `conn.enable_load_extension(True); sqlite_vec.load(conn); conn.enable_load_extension(False)`. Implemented in `sagerag/schema.py:connect`.
  - **DDL:** `CREATE VIRTUAL TABLE vec_chunks USING vec0(embedding FLOAT[768]);`. The rowid is explicit on insert and is set to `chunks.id`: `INSERT INTO vec_chunks(rowid, embedding) VALUES (?, ?)`.
  - **Vector encoding:** pass `sqlite_vec.serialize_float32(list_of_floats)` (packed little-endian float32 bytes). A wrong-length vector raises `Dimension mismatch for inserted vector for the "embedding" column. Expected N dimensions but received M.`
  - **KNN query forms, all three accepted by 0.1.9 (each returned `(rowid, distance)` ascending):** `SELECT rowid, distance FROM vec_chunks WHERE embedding MATCH :q AND k = :k` (project standard; ordered by distance without an ORDER BY, and `ORDER BY distance` may be appended); `... WHERE embedding MATCH :q ORDER BY distance LIMIT :k`; `... WHERE embedding MATCH :q LIMIT :k`. A bare `MATCH :q` with neither `LIMIT` nor `k =` fails: `A LIMIT or 'k = ?' constraint is required on vec0 knn queries.` Default metric is L2 distance (smaller is nearer).
  - **Join-back:** `rowid` equals `chunks.id`; the retrieval sprint joins to `chunks`/`sources` for `text`, `rel_path`, `section`.
  - **Retrieve dense query (sprint 011, VERIFIED 2026-12-05 against 0.1.9 with bound parameters):** `SELECT rowid, distance FROM vec_chunks WHERE embedding MATCH ? ORDER BY distance LIMIT ?` with `(sqlite_vec.serialize_float32(qvec), dense_k)`. On a 3-row table it returned the same `(rowid, distance)` pairs, ascending, as `MATCH ? AND k = ?`. `retrieval.py` uses the `ORDER BY distance LIMIT ?` form (the spec section 5 form). Distances are L2, not squared (a 0.13 squared gap reads as 0.3606).
- **SQLite FTS5** — bridge mapping VERIFIED 2026-12-04 (sprint 001) against SQLite 3.53.4 via Python `sqlite3`.
  - **DDL:** `CREATE VIRTUAL TABLE fts_chunks USING fts5(text, content='chunks', content_rowid='id');`
  - **Population:** an external-content index does not populate itself. Before any insert it matches nothing (`MATCH 'gamma'` returned `[]` with rows already in `chunks`). The build pipeline populates it manually: `INSERT INTO fts_chunks(rowid, text) SELECT id, text FROM chunks;` (verified), or per row `INSERT INTO fts_chunks(rowid, text) VALUES (:id, :text)`. No triggers are installed by `create_schema`; the build pipeline owns keeping `fts_chunks` in step with `chunks` (insert rows after the `chunks` insert; rebuild the whole pack rather than update in place).
  - **Query:** `SELECT rowid FROM fts_chunks WHERE fts_chunks MATCH 'word'`. Hits are `chunks.id` values.
  - **Scoring:** `SELECT rowid, bm25(fts_chunks) FROM fts_chunks WHERE fts_chunks MATCH :q ORDER BY bm25(fts_chunks)`. `bm25()` returns a float where lower (more negative) is a better match; ascending order is best-first. Scores on a tiny corpus are near zero (about `-1e-06`) and only the order is meaningful.
  - **Retrieve keyword query and MATCH escaping (sprint 011, VERIFIED 2026-12-05):** `SELECT rowid, bm25(fts_chunks) AS s FROM fts_chunks WHERE fts_chunks MATCH ? ORDER BY s LIMIT ?`. A raw user string raises on SQLite 3.53.4: `C-store` gives `no such column: store`, `a "quote` gives `unterminated string`, `foo AND` and `NEAR(x` give `fts5: syntax error`. Rule (`sagerag.retrieval.fts_query`): take the `\w+` tokens of the query, wrap each in double quotes, join with ` OR `; so `the C-store design` becomes `"the" OR "C" OR "store" OR "design"`. Tokens are quoted, so `AND`/`OR`/`NOT`/`NEAR` are plain terms; OR (not implicit AND) lets a natural-language query match on any token while bm25 still ranks multi-token hits first. A query with no word tokens skips the keyword search (empty list, `KEYWORD_RANKED candidate_count=0`) rather than issuing an empty MATCH.
- **Embedding model** — **Qwen3-Embedding** (default 0.6B; 4B/8B where there is a GPU). Apache-2.0, Matryoshka (selectable dim), 32K context; the strongest open retrieval embedder (0.6B ~64.3 MTEB vs nomic ~62.3; 8B ~70.6). Chosen on merit, not availability. SageRAG embeds through the `Embedder` interface; the default adapter loads the model in-process (`sentence-transformers`), so no server is required.
- **Embedder/Generator adapters (optional)** — a local model server such as **Ollama** (`POST /api/embed`, `POST /api/generate`, batched/`stream:false`), a local CLI such as `claude` (generator), or a remote API. Each is one adapter behind the interface (user decision 2026-12-04, `BLACKBOARD.md`); the build and retrieve pipelines depend on the interface, not on any backend. The model and adapter are recorded in each pack's `pack.json` `embedding` block. Confirm an adapter's real API against its installed version at the sprint that implements it.
  - **Ollama embed adapter** — bridge mapping VERIFIED 2026-12-04 (sprint 005) against the Ollama running on this machine with `embeddinggemma-2:latest` (capabilities `["embedding", ...]`, 768-dim). Request: `POST {base_url}/api/embed`, `Content-Type: application/json`, body `{"model": "<name>", "input": ["text", ...]}` (a list batches). Response 200: `{"model": "...", "embeddings": [[float, ...], ...], "total_duration", "load_duration", "prompt_eval_count"}`; one vector per input, in order, all one dimension. Unknown model: HTTP 404 `{"error": "model 'x' not found"}` (urllib raises `HTTPError`; connection refused raises `URLError`; the build turns either into `EMBED_FAILED`, exit 1). `GET /api/tags` lists installed models. `base_url` resolves explicit arg, then `OLLAMA_BASE_URL`, then `http://localhost:11434`. Owner `sagerag/embedding.py` (`OllamaEmbedder`, stdlib `urllib.request`, no new dependency).
- **`docling` structure: headings, chunker, labels** — bridge mapping VERIFIED 2026-12-28 (sprint 046) against `docling` 2.156.0 / `docling-core` 2.109.0 by reading the installed source and converting whole books. **Read this before writing anything that finds structure in a document.**
  - Heading levels are off by default: every heading is level 1. `PdfPipelineOptions.heading_hierarchy_options.enabled = True` sets them from the PDF's bookmarks, then numbering, then font. It matches a bookmark by title and page, and turns a list item it names into a heading. It does not look at page headers; `sagerag/docling_headings.py` does, through `PdfFormatOption(pipeline_cls=...)`, by replacing `heading_hierarchy_model` on the pipeline.
  - `docling_core.transforms.chunker.hybrid_chunker.HybridChunker(tokenizer=, serializer_provider=)` cuts along the document's structure to `max_tokens`, joins small neighbours under one heading, repeats a table's header when it splits it, and has no overlap. `chunk.meta.headings` is the heading path, `chunk.meta.doc_items` the items, each with `prov[*].page_no` and `label`. The tokenizer is `HuggingFaceTokenizer.from_pretrained(model_name=, max_tokens=)`, or `OpenAITokenizer` over `tiktoken`.
  - Tables are written as "row, column = value" unless the provider returns `ChunkingDocSerializer(table_serializer=MarkdownTableSerializer())`.
  - Contents pages and back indexes carry the label `document_index`, with no setting needed. Leave them out by taking it from `params.labels`.
  - Words inside a picture are dropped unless the serializer's `traverse_pictures` is True, in the chunker and in `export_to_markdown`.
  - `doc.export_to_markdown(page_no=n)` gives one page.
  - Seen and not used: `do_code_enrichment` (a model that rereads code), `do_formula_enrichment`, `do_picture_description` (we caption with Ollama, `sagerag/captioning.py`).
- **`pypdfium2` outline** — bridge mapping VERIFIED 2026-12-27 (sprint 038) by reading the outline of the 14 PDFs in `corpora/`. `PdfDocument(path).get_toc()` yields bookmarks in order: `.level` from 0, `.get_title()`, `.get_dest()` (may be None), and `.get_dest().get_index()`, the page index from 0. 13 of the 14 have an outline; Refactoring has none. Owner `sagerag/extraction.py` (`pdf_outline`).
- **`docling`** — bridge mapping VERIFIED 2026-12-05 (sprint 007) against `docling` 2.156.0 (`docling-core` 2.109.0, pip, `.venv`) by converting the Kleppmann PDF (4.4 MB, 155 s on this machine, RapidOCR runs on image regions and logs `RapidOCR returned empty result!` repeatedly; harmless). Call: `from docling.document_converter import DocumentConverter; doc = DocumentConverter().convert(str(path)).document; md = doc.export_to_markdown()`; `convert` returns a `ConversionResult`, `.document` is a `DoclingDocument`. Counts: `element_count = sum(1 for _ in doc.iterate_items())` (tree walk over text, headings, list items, tables, pictures, code, formulas; 4433 for the book, against 7298 in `len(doc.texts)`, since `iterate_items` skips furniture layers); `table_count = len(doc.tables)` (7); `figure_count = len(doc.pictures)` (115). Markdown output was 1,119,672 chars and chunked to 539 chunks at 800 tokens. Lazy import inside `DoclingExtractor.extract`; the converter is built once per extractor instance (model load is the slow part). First run downloads layout models from the HF Hub (unauthenticated warning only). Heavy dependency (pulls torch); permitted, owner `sagerag/extraction.py`.
- **`docling` pictures (figure images)** — bridge mapping VERIFIED 2026-12-05 (sprint 008) against `docling` 2.156.0 / `docling-core` 2.109.0 by reading the installed source and running the Kleppmann PDF. `doc.pictures` is a list of `PictureItem` (a `FloatingItem`). PNG bytes: `pic.get_image(doc)` returns a PIL image (`self.image.pil_image` if set, else the page image cropped to the item's bbox) or `None` when no page image exists. Page images exist only if the converter is built with `DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=PdfPipelineOptions(generate_picture_images=True, images_scale=2.0))})`; the default (`generate_picture_images=False`) makes `get_image` return `None`. Encode: `img.convert("RGB").save(BytesIO(), format="PNG")`. Page and bbox: `pic.prov[0]` is a `ProvenanceItem` with `page_no` (1-based int) and `bbox` (`BoundingBox` with `l,t,r,b` and `coord_origin`, PDF points); stored in `figures.bbox` as JSON `{"l","t","r","b","origin"}`. Nearby caption: `pic.caption_text(doc)` (the document's own "Figure N-M." text, `""` when none). A picture with no provenance or no image is not returned in `ExtractResult.figures`; `figure_count` still counts it and `build_pack` emits `FIGURE_UNCAPTIONED(reason="no_image", page=0)` for the difference. Owner `sagerag/extraction.py`.
- **`docling` page provenance (page map)** — bridge mapping VERIFIED 2026-12-05 (sprint 013) against `docling` 2.156.0 / `docling-core` 2.109.0 by reading `docling_core/transforms/serializer/{common,markdown}.py` and running the Kleppmann PDF. `doc.export_to_markdown()` flattens through `MarkdownDocSerializer`; `serialize_doc(parts=...)` receives one `SerializationResult` per top-level body part (`.text`, and `.spans`, a list of `Span(item=<DocItem>)` with `item.prov[*].page_no`, 1-based PDF page index) and joins the non-empty texts with `"\n\n"`. `sagerag.extraction._markdown_with_pages` subclasses `MarkdownDocSerializer` (default `MarkdownParams()`), captures those parts, and records `(char_offset, page_no)` where each part starts (offset += `len(text) + 2`), keeping a breakpoint only when the page changes. The returned text equals `export_to_markdown()` byte for byte (verified: 1,121,187 chars, 3,961 parts, 479 breakpoints), so the chunker sees the same string as before and chunk boundaries and sections are unchanged (539 text chunks before and after). `ExtractResult.page_map` carries the breakpoints (`None` for `TextExtractor`); `sagerag.extraction.page_at(page_map, offset)` returns the page of the last breakpoint at or before `offset`. Rule: a chunk takes the page of its `char_start`; `chunks.page` is NULL for a pageless source. Known limit: granularity is the top-level part, so a paragraph Docling merged across a page break (162 of 3,961 parts) counts as the page it starts on, and a chunk that begins inside such a paragraph's continuation cites the paragraph's first page. Cross-checked against the PDF text layer (pypdfium2): 529 of 539 text chunks locatable, all 529 on the cited page, 0 wrong. Owner `sagerag/extraction.py`; the page is attached in `build_pack`, not in the chunker.
- **`docling` picture classification (decorative filter)** — bridge mapping VERIFIED 2026-12-05 (sprint 009) against `docling` 2.156.0 / `docling-core` 2.109.0 by reading the installed source (`docling/models/stages/picture_classifier/document_picture_classifier.py`) and running the Kleppmann PDF. Enable: `PdfPipelineOptions(..., do_picture_classification=True)`; it runs inside the same `convert` call. The class label lives at `pic.meta.classification` (a `PictureClassificationMetaField` with `predictions: list[PictureClassificationPrediction(class_name, confidence, created_by)]`); the top class is `pic.meta.classification.get_main_prediction().class_name` (highest confidence). `pic.meta` is `None`/classification `None` for an unclassified picture. The older `pic.annotations` (`PictureClassificationData.predicted_classes`) is also populated (`_keep_deprecated_annotations=True`) but is marked deprecated in the source; read `meta.classification`, not it. Labels are the `PictureClassificationLabel` values (`logo`, `icon`, `bar_code`, `qr_code`, `signature`, `stamp`, `page_thumbnail`, `bar_chart`, `flow_chart`, `photograph`, `other`, ...). Decorative-class policy: `sagerag.extraction.DECORATIVE_CLASSES = {logo, icon, bar_code, qr_code, signature, stamp, page_thumbnail}`; a picture whose top class is in that set goes to `ExtractResult.decoratives` (`DecorativeFigure(page, reason=<class>)`) and `build_pack` emits `FIGURE_SKIPPED`; every other class, `other`, and an unclassified picture is kept as a content figure (err toward keeping). `SOURCE_EXTRACTED.figure_count` is the content count; content + `FIGURE_SKIPPED` = total pictures Docling found. Owner `sagerag/extraction.py`.
- **Ollama vision caption (`Captioner` adapter)** — bridge mapping VERIFIED 2026-12-05 (sprint 008) against the Ollama on this machine with `qwen2.5vl:7b` (pulled this sprint; the tag exists, no fallback model was needed; 6.0 GB). Request: `POST {base_url}/api/generate`, `Content-Type: application/json`, body `{"model": "qwen2.5vl:7b", "prompt": "<context + instruction>", "images": ["<base64 PNG, no data: prefix>"], "stream": false}`. Response 200: `{"model", "created_at", "response": "<caption text>", "done": true, "done_reason", "context", "total_duration", "load_duration", "prompt_eval_count", "eval_duration", ...}`; the caption is `response`. A synthetic 500x250 PNG of a leader/two-follower box diagram returned a correct multi-paragraph description in 2.9 s warm. Errors surface as urllib `HTTPError`/`URLError`; the build turns any exception into `FIGURE_UNCAPTIONED(reason="caption_failed: ...")`. `base_url` resolves explicit arg, then `OLLAMA_BASE_URL`, then `http://localhost:11434`; the model for `default_captioner()` is env `SAGERAG_VLM`, else `qwen2.5vl:7b`. Owner `sagerag/captioning.py` (stdlib `urllib.request`, no new dependency).
  - **Storage convention (sprint 008):** `figures.image_path` is relative to the pack directory (`figures/<n>.png`, `n` global per build, from 1) so a pack stays relocatable; `figures.caption` holds the VLM caption when captioned, else the document's nearby caption. `SOURCE_CHUNKED.chunk_count` counts a source's text chunks plus its `figure_caption` chunks, so it still equals that source's rows in `chunks`.
- **`tiktoken`** — bridge mapping VERIFIED 2026-12-04 (sprint 003) against `tiktoken` 0.14.0 (pip, `.venv`): `enc = tiktoken.get_encoding("cl100k_base")` (`enc.name == "cl100k_base"`, `n_vocab == 100277`); count with `len(enc.encode(s, disallowed_special=()))` (default `encode` raises on special-token text such as `<|endoftext|>`); `enc.decode_with_offsets(tokens)` returns `(text, char_offsets)`. First `get_encoding` call downloads the BPE file and caches it (set `TIKTOKEN_CACHE_DIR` for offline builds). Permitted dependency; owner `sagerag/chunking.py`.

---

## Vocabulary discipline overrides

- **Validator-extras posture:** strict (agent-resolved 2026-12-04; see `BLACKBOARD.md ## Decisions`).
- **View-payload-universal convention:** not applicable (no view category; no UI).
- **Vocabulary location:** `signals/0.7.json`; the installed copy is `sagerag/vocab/0.7.json`.
- **Vocabulary CI gate command:** pending — a `scripts/check_vocab.py` that greps emit sites against `signals/0.1.json`, to be written when the first code sprint adds emit calls.

---

## Build and verification commands

*Per the dual contract: the Agent runs these at sprint close and reports exit codes; a failure is diagnosed, not blindly retried.*

*Interpreter: `~/sagerag/.venv/bin/python` (Homebrew Python 3.12). The python.org 3.13 build cannot load SQLite extensions; see the interpreter Decision in `BLACKBOARD.md` and the `sqlite-vec` bridge mapping.*

- **Primary test:** `.venv/bin/python -m pytest` — expected exit 0
- **Vocabulary parse check:** `.venv/bin/python -c "import json; json.load(open('signals/0.7.json'))"` — expected exit 0
- **CLI smoke:** `.venv/bin/python -m sagerag --help` — expected exit 0 (once the CLI exists)

The default embedder loads Qwen3-Embedding in process (`sentence-transformers`); its weights download once on first use (cache for offline/CI). A sprint that embeds or builds needs that model available; a sprint that exercises the Ollama adapter additionally needs Ollama running at `http://localhost:11434` with the chosen model pulled. The embed/profile sprints' observation contracts name whichever precondition they use.

---

## Observation and end-to-end test harness

*SageRAG has no UI, so the observation contract (hard rule 9 / technique #24) drives the real CLI and the real MCP stdio server and asserts a captured signal trace, per TECHNIQUES #38 and foundation 02's `assert_signal` primitive. Behavior sprints and the `N.INT` acceptance sprints use this harness.*

- **Signal spine:** `sagerag/signals.py` loads `signals/0.1.json` into a `SignalEmitter` (`sdd-kit-3/lib/sdd.py`) and exposes the project's `emit`. Built before the build-pipeline sprint so every later behavior sprint can capture its trace.
- **Signal sink:** flag-driven `--signals-out=PATH` writes the run's trace as JSONL (side-effect-only; the main path does not depend on it), per TECHNIQUES §2 CLI "flag-driven instrumentation" and the `wordcount` example. The out-of-process witness for the CLI build and the stdio server; `last_trace.json` remains the retrieve-only witness that `sagerag inspect last` reads.
- **Test capture:** in-process tests snapshot the `SignalEmitter` buffer (the `wordcount` `test_scanner.py` pattern); out-of-process e2e tests read the JSONL sink; both assert the tag sequence, payloads, and the `signals/0.1.json` invariants (once-per-session terminals, rank-before-fuse, per-file exclusivity, embed pairing).
- **Deterministic embedder:** a fixed-vector stub embedder, gated by environment so it cannot ship (technique #48), makes the KNN/FTS5/RRF ordering reproducible. Deterministic e2e tests assert exact fused ids with the stub; integration e2e tests assert the trace shape and the knowledge/style split against real backends available on this machine — the default in-process Qwen3-Embedding embedder, an Ollama-served model, and a tool-using client (the `claude` CLI, or a tool-using model on Ollama) driving the MCP server. They run when the backend is present and skip when it is not; the stub run is the CI floor.
- **Driving the CLI:** run `python -m sagerag <args> --signals-out=<tmp>.jsonl`, assert exit code and the JSONL trace. **Driving the server:** start the stdio server, speak MCP (`initialize`, `tools/list`, `tools/call` retrieve), assert the returned block and `last_trace.json`.
- **`N.INT` acceptance (technique #16):** Phase 1 ends with an integration sprint — build a knowledge pack from the fixture corpus end-to-end, assert the captured build trace against the vocabulary. Phase 3 ends with the spec §8 acceptance test — one retrieve over a knowledge pack and a style pack yields a `KNOWLEDGE_CONTEXT` block and a separate `STYLE_CONTEXT` block, and `inspect last` shows the dense/keyword/fused ids. Fixture corpus: a small `tests/fixtures/` tree (a few `.md`/`.txt` knowledge files; a few short prose files for style), the reproducible-session baseline (foundation 02).

---

## Hand-author log

*Per hard rule 10. A bypass of the card-and-contract flow is logged here the same turn and stated in chat.*

- **2026-12-28, sprints 007–045** — Not a bypass of the cards but of rule 5's reading: Docling's heading step, chunker and `document_index` label were in the installed source, and `chunking.py`'s use on PDFs, `is_toc_like` and `titles.py` were written without looking for them. Found when the owner said the data was being patched and not the process.
- **2026-12-27, sprint 038** — `ExtractResult.pages`, `.outline` and `pdf_outline` were written in `sagerag/extraction.py` before the card and before vocabulary v0.7, to start a slow read of the PDFs early. Caught the same day when the owner asked whether the method was being followed. The card was then written, and the contract applies to the result.
- **2026-12-27, sprints 031–036 and the main-help change** — Bypassed: sprints 031–035 were tested together and not one at a time; 036's card was written after its code; the `--help` change had no card; no Rubber Duck Pass was written for any of them. The tests passed in each case.

---

## Sprint cadence policy

One continuous band; every card is self-reviewed and executed without a go/revise wait. Phases:

- **Phase 0 (Vocabulary Session):** lock `signals/0.1.json` + rationale; Sprint 0.
- **Phase 1 (Build step):** done through the stub/text path — the `pack.db` schema, the signal spine, chunking, embedding, `build_pack`, and the `add`/`build` CLI (sprints 001–006). What remains is the round-2 ingestion: the `Extractor` interface + Docling (PDF/EPUB/DOCX/HTML), table serialization, figure captioning via the `Captioner`, OCR, and provenance on chunks — ending with an `N.INT` sprint that ingests the Kleppmann PDF end to end and asserts the captured trace and the cited pages. (The round-1 text-only build is superseded; see the 2026-12-05 restart Decision.)
- **Phase 2 (Retrieval + server):** dense/keyword/RRF retrieval, the context blocks, the MCP `retrieve` tool over stdio, `last_trace.json`, `sagerag inspect last` — ending with an `N.INT` sprint that drives the real stdio server and asserts the retrieve trace.
- **Phase 3 (Style packs):** style chunking at 300 tokens, profile generation, the `STYLE_CONTEXT` block — ending with the `N.INT` spec §8 acceptance test (the knowledge/style split, deterministic with the stub embedder, and as an integration test against the real backends on this machine — the default Qwen3-Embedding embedder and a real MCP tool-using client).
- **Phase 6 (Docling's structure):** sprints 046–049. Ingestion keeps the structure Docling finds.
- **Phase 5 (Lookup):** sprints 037–045. Better packs (title paths, only the book's text, whole pages), opening a page, and the MCP surface that tells a model what there is.
- **Phase 4 (Reshape):** sprints 031–036, closed 2026-12-27. A pack is text; the knowledge/style type of phases 1–3 is gone. 036 made the terminal output readable.

---

## Project-specific user-only questions

*The closed set in AGENTS.md, named concretely for this project. No categories added.*

- Whether to add a runtime dependency beyond the stack Decision (`mcp`, `sqlite-vec`, `tiktoken`, an Ollama HTTP client) — category: the dependency is recorded as an agent-resolved decision and the permitted list updated; only a dependency that spends money or needs an account is user-only, and none here do.

---

*WORKING_AGREEMENT.md for SageRAG. Classes CLI + LLM-integration + backend/data-pipeline. Strict validator extras. Four external surfaces need bridge mappings before their sprints. Canonical homes are planned, not locked.*
