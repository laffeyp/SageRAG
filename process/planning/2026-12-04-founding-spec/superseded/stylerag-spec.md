# StyleRAG — build spec

StyleRAG is a build step plus an MCP server. The build step turns a folder of the user's text into a pack: a SQLite database of chunks, their embeddings, and a keyword index. The server runs over stdio and answers retrieval requests from a client model — Claude Code, Grok Build CLI, or any MCP-client host around an open-source model. The runtime server never calls a model and never generates. The build step calls a local model twice: once to embed chunks, and once (style packs only) to write the style profile.

Stack: Python 3.11+. Storage in SQLite with the `sqlite-vec` extension for vectors and FTS5 for keyword search. MCP via the `mcp` Python SDK. Embedding and profile generation each sit behind a small interface — `Embedder` (text → vector) and `Generator` (prompt → text). The default embedding model is **Qwen3-Embedding**; the default generator is a local model. How each model is served — in process, a local model server such as Ollama, a local CLI such as `claude`, or a remote API — is a swappable adapter. StyleRAG does not depend on Ollama; Ollama is one adapter among several.

---

## 1. Pack on disk

```
<project>/
  packs/<name>.<type>/
    pack.json
    pack.db
    build_report.json       -- skips and errors from the last build of this pack
    profile.md              -- style packs only; human-readable copy of meta.style_profile
  last_trace.json           -- the last retrieve, written by the server, read by `inspect last`
```

`type` is `knowledge` or `style`.

### pack.json

```json
{
  "name": "software-architecture",
  "type": "knowledge",
  "embedding": { "model": "qwen3-embedding-0.6b", "dim": 1024, "adapter": "sentence-transformers" },
  "chunking":  { "strategy": "heading_aware", "target_tokens": 800, "overlap": 0.15 },
  "retrieval": { "dense_k": 30, "keyword_k": 30, "rrf_k": 60, "top_m": 8 },
  "built_at": "2026-12-04T10:00:00Z",
  "source_count": 12,
  "chunk_count": 843
}
```

Style packs use `target_tokens: 300`. The embedding model and its dimension are fixed at build (`adapter` records how that model was served); a pack is queried only with the model that built it. Changing the model is a rebuild. Qwen3-Embedding uses Matryoshka representation, so the stored dimension is selectable; the example above keeps the model's native 1024.

### pack.db — tables

```sql
CREATE TABLE sources (
  id           INTEGER PRIMARY KEY,
  path         TEXT NOT NULL,          -- absolute path at build time
  rel_path     TEXT NOT NULL,          -- path relative to the source dir, shown in results
  content_hash TEXT NOT NULL           -- sha256 of file bytes; unchanged hash skips re-embed
);

CREATE TABLE chunks (
  id          INTEGER PRIMARY KEY,
  source_id   INTEGER NOT NULL REFERENCES sources(id),
  text        TEXT NOT NULL,
  char_start  INTEGER NOT NULL,
  char_end    INTEGER NOT NULL,
  section     TEXT                      -- heading path, e.g. "Architecture > Principles"
);

-- sqlite-vec virtual table; one row per chunk, same rowid as chunks.id
-- dim = the embedding model's dimension, set at build (Qwen3-Embedding-0.6b = 1024)
CREATE VIRTUAL TABLE vec_chunks USING vec0(
  embedding FLOAT[1024]
);

-- FTS5 over chunk text; external-content table mirrors chunks
CREATE VIRTUAL TABLE fts_chunks USING fts5(
  text,
  content='chunks',
  content_rowid='id'
);
```

Style packs add a `meta(key TEXT PRIMARY KEY, value TEXT)` table to `pack.db`. The style profile is stored there under key `style_profile`; that row is the source of truth the server reads. The build also writes the same text to `profile.md` for a person to read. Knowledge packs have no `meta` table.

---

## 2. Build step (CLI)

```
stylerag add <type> <dir> --name <name>   register a source dir (writes an entry; no build)
stylerag build [<name>]                   build all registered packs, or one by name
stylerag packs                            list packs: name, type, chunk count, built_at
stylerag inspect last                     print the last retrieve trace (see §5)
```

Exit codes: `0` success; `1` unrecoverable error (dir missing, embedding backend unreachable); `2` partial (built, some source files skipped).

### build pipeline, per source file

1. **Read bytes.** Compute sha256. If a `sources` row exists with the same `content_hash`, skip the file (its chunks are current).
2. **Extract text.** `.txt`, `.md`, and code files (`.py .js .ts .go .rs .java .c .h .cpp .rb .sh .sql` and similar) read as UTF-8. A file with a null byte in its first 1024 bytes is skipped (binary); a UTF-8 decode error skips it. Skips go in `build_report.json`.
3. **Chunk** (see §3). Each chunk records `char_start`, `char_end`, and `section`.
4. **Embed** (see §4). One vector per chunk.
5. **Write** rows to `sources`, `chunks`, `vec_chunks`, and `fts_chunks` in one transaction per file.
6. **Style packs:** after all files, generate `profile.md` (see §6) and store it under `meta.style_profile`.
7. Write `pack.json` and `build_report.json`.

---

## 3. Chunking

Token count uses `tiktoken` with the `cl100k_base` encoding as a stable counter (independent of the embedding model).

**heading_aware** (default):

1. Split markdown on ATX headings (`#`..`######`). Each section carries its heading path as `section`.
2. Pack consecutive paragraphs of a section into a chunk until adding the next paragraph would exceed `target_tokens`. Emit the chunk; begin the next with an overlap of the trailing `overlap × target_tokens` tokens of the previous chunk.
3. A single paragraph larger than `target_tokens` splits on sentence boundaries; a single sentence larger than `target_tokens` splits on a hard token window.
4. Non-markdown text (plain `.txt`, code) has no headings: `section` is null and the text is packed by the same token rule from the top.

Knowledge `target_tokens` = 800, style = 300; `overlap` = 0.15 for both.

---

## 4. Embedding

Embedding goes through the `Embedder` interface — one call, `embed(texts: list[str]) -> list[list[float]]`, batched at 64 texts. The default model is **Qwen3-Embedding** (0.6B for a laptop, 4B/8B where there is a GPU; all Apache-2.0, Matryoshka, 32K context). The build step and the query path (§5) use the same interface and the same model a pack was built with.

How the model runs is an adapter behind that interface:

- **in-process** (default): load the model locally (e.g. `sentence-transformers`), no server;
- **HTTP**, e.g. a local Ollama server: `POST http://localhost:11434/api/embed` with `{ "model": "<model>", "input": [...] }` returning `{ "embeddings": [[float, ...], ...] }`;
- **remote API**: any service exposing an embeddings endpoint.

The adapter and model are recorded in `pack.json` (`embedding`). Vectors store as float32 in `vec_chunks` at the chunk's `id`.

---

## 5. Retrieval

`retrieve(query, packs)` runs, for each named pack:

1. **Dense.** Embed `query` through the `Embedder` with the model that built the pack. 
   `SELECT id, distance FROM vec_chunks WHERE embedding MATCH :qvec ORDER BY distance LIMIT :dense_k` (default 30). Rank by ascending distance, 1..N.
2. **Keyword.** 
   `SELECT id, bm25(fts_chunks) AS s FROM fts_chunks WHERE fts_chunks MATCH :query ORDER BY s LIMIT :keyword_k` (default 30). Rank by ascending bm25, 1..N.
3. **Fuse (RRF).** For each chunk `c` appearing in either list, `score(c) = Σ_lists 1 / (rrf_k + rank_list(c))`, `rrf_k = 60`. A chunk absent from a list contributes nothing from it. Sort by `score` descending; keep the top `top_m` (default 8).
4. **Fetch** `text`, `rel_path`, `section` for the kept chunk ids from `chunks` joined to `sources`.

The server returns one text block. Knowledge:

```
KNOWLEDGE_CONTEXT (pack: software-architecture)
Use these passages as fact. Do not assert beyond them.

[1] refactoring.md > Dependency Inversion
<chunk text>

[2] coupling.md > Interfaces
<chunk text>
```

Style:

```
STYLE_CONTEXT (pack: reflective-essayist)
Match this voice. Do not use it as fact; do not copy its wording.

<profile.md contents>

Examples:
[1] <chunk text>
[2] <chunk text>
```

When several packs are active, their blocks concatenate, each with its own header. A style pack's primary content is its profile; the fused chunks are appended as examples.

On each `retrieve` the server overwrites `last_trace.json` at the project root with the trace: per pack, the dense and keyword candidate ids with their ranks, the fused scores, and the `top_m` ids returned. `stylerag inspect last` is a separate process from the stdio server, so it cannot read the server's memory; it reads and prints `last_trace.json`. If the file is absent, no retrieve has run yet and `inspect last` says so.

---

## 6. Style profile

Built once, after chunking, through the `Generator` interface — one call, `generate(prompt) -> text`, with the profile prompt plus up to 40 sampled chunks. The generator is a swappable adapter behind that interface: a local model server (e.g. Ollama `POST /api/generate` with `{ "model": "<generator>", "prompt": "...", "stream": false }`), a local CLI such as `claude`, or a remote API. The default is a local generator.

The prompt asks for a prose description of the voice: sentence length, diction, register, rhetorical moves, what to avoid. Output is stored under `meta.style_profile` and written to `profile.md`. This generate call and the embed call (§4) are the only two model calls the build makes; the runtime server makes neither.

---

## 7. MCP server

One stdio server (`mcp` Python SDK). It answers the standard JSON-RPC methods.

**tools/list** returns:

```json
{
  "name": "retrieve",
  "description": "Retrieve context from StyleRAG packs for the current task.",
  "inputSchema": {
    "type": "object",
    "properties": {
      "query": { "type": "string" },
      "packs": { "type": "array", "items": { "type": "string" } }
    },
    "required": ["query"]
  }
}
```

**tools/call** (`retrieve`) runs §5 and returns `{ "content": [ { "type": "text", "text": "<block>" } ] }`. If `packs` is omitted, it uses the session's active packs (set by the prompts below); if none are active and none are given, it returns an empty block naming that no pack is active.

**prompts/list** returns `knowledge` and `style`, each taking one argument `name`. **prompts/get** for `knowledge` with `name=X` adds `X` to the session's active knowledge packs and returns a short user-role message stating `X` is active for retrieval; `style` does the same for style packs. In Claude Code these are the slash commands `/mcp__stylerag__knowledge` and `/mcp__stylerag__style`.

**resources/list** returns one resource per built pack, URI `stylerag://pack/<name>`. **resources/read** returns the pack's `pack.json` plus its profile (style) so a client can `@`-mention a pack directly.

Session state (active packs) lives in the server process for the life of the stdio connection.

---

## 8. MVP boundary

v1: `stylerag add knowledge` and `stylerag add style`, `stylerag build`, the `pack.db` schema, embedding through the `Embedder` interface with the default model (Qwen3-Embedding), the §6 profile generation for style packs, the `retrieve` tool over stdio returning a `KNOWLEDGE_CONTEXT` block and a `STYLE_CONTEXT` block kept separate (§5), and `inspect last`. The server is callable by any MCP tool-using client — the local `claude` CLI, a tool-using model served by Ollama, a local codex, or Claude Code. The client names packs in the `retrieve` call's `packs` argument; no session state yet.

Done when the same question, retrieved against a knowledge pack and a style pack, yields a knowledge block of grounding chunks and a separate style block of profile-plus-examples — the style source shaping voice without entering the knowledge block — and `inspect last` shows the dense, keyword, and fused ids for each pack. This is the smallest version that proves the knowledge/style split, not only that retrieval runs.

Follow-on, same machinery: the `knowledge`/`style` prompts and in-server session state, so a pack activates by name and persists across turns; the resource surface; additional source formats (`.pdf`, `.docx`) each with its own extractor in step §2.2.
