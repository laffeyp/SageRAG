# Sprint 011 — retrieve: dense + keyword + RRF, with context blocks and a trace

---

```yaml
---
id: 011
status: closed
phase: 2
pass_kind: functional
---
```

---

## scope

Build the `retrieve` operation (spec §5), the core of Phase 2. For each named pack: embed the query with the pack's own model; run dense KNN over `vec_chunks` and keyword bm25 over `fts_chunks`; fuse the two ranked lists with Reciprocal Rank Fusion; fetch the top `top_m` chunks' `text`, `rel_path`, `section`, `kind`; and assemble one context block — `KNOWLEDGE_CONTEXT` for a knowledge pack, `STYLE_CONTEXT` for a style pack — kept separate per pack. Overwrite `last_trace.json` with the per-pack dense/keyword candidate ids and ranks, the fused scores, and the returned ids. This is the engine behind the spec §8 knowledge/style split; the MCP server that exposes it is sprint 012, not here.

Provenance cites `rel_path` and `section` — the columns `chunks` actually has. The `chunks` table has no `page` column (see the BLACKBOARD drift entry, 2026-12-05 phase 2 entry); page provenance is a separate sprint, and the §8 "cites its page" line waits on it. Do not add a `page` column here.

Done when a deterministic retrieve over a built knowledge pack and a built style pack emits the full retrieve trace, writes `last_trace.json`, returns a `KNOWLEDGE_CONTEXT` block and a separate `STYLE_CONTEXT` block with hand-verifiable RRF ordering and `[n] rel_path > section` provenance lines, and a real-Ollama retrieve over a small pack returns the chunk that contains a known query term. No new vocabulary.

---

## prerequisites

- Sprints 0, 001–010; vocabulary v0.3 locked (`signals/0.3.json`). The retrieve and serve tags are already in v0.3; this sprint emits the retrieve ones and declares no new tag.

---

## context_files

- `sdd-kit-3/AGENTS.md` (read in full).
- `stylerag-spec.md` §5 (the retrieval algorithm, the two block formats, `last_trace.json`) and §7 (how the server will call this — context only, not built here).
- `stylerag-spec-round-2.md` §5 (the server embeds the query, does not generate) and §8 (the acceptance; note the page-provenance caveat above).
- `signals/0.3.json` — the retrieve tags and payloads: `QUERY_RECEIVED(query_chars, packs)`, `QUERY_EMBEDDED(dim, model)`, `QUERY_EMBED_FAILED(reason, model)`, `DENSE_RANKED(pack_name, candidate_count)`, `KEYWORD_RANKED(pack_name, candidate_count)`, `RESULTS_FUSED(pack_name, fused_count, top_m)`, `CONTEXT_BLOCK_BUILT(pack_name, pack_type, block_kind, chunk_count)`, `RETRIEVE_COMPLETE(block_count, trace_path, elapsed_seconds)`, `QUERY_UNANSWERED(reason)`. Read the ordering/framing constraints on the `retrieve_run`.
- `stylerag/schema.py` (the `chunks`, `vec_chunks`, `fts_chunks`, `sources` tables), `stylerag/embedding.py` (the `Embedder` protocol, `OllamaEmbedder`, `SentenceTransformerEmbedder`, `default_embedder`, the `<adapter>:<model>` factory), `stylerag/build.py` (how a pack's `pack.json` records `embedding.adapter`/`model` and `pack_type`; how chunks were written), `stylerag/signals.py` (the emitter), `stylerag/cli.py` (the `registry.json` and pack-dir layout).
- `WORKING_AGREEMENT.md` — the `.venv` interpreter; the sqlite-vec and FTS5 bridge notes (extend them, below); the canonical-home registry (register `retrieval.py` and `blocks.py`).
- `BLACKBOARD.md ## Decisions` — the stub-embedder two-level test decision (2026-12-04), the provider-neutral/Qwen3 default, the `last_trace.json` signal-sink decision.

The builder may read more of the kit but need not.

---

## signal contract

### Emits (all already in v0.3 — no new tags)

Per retrieve run, in order:
- `QUERY_RECEIVED(query_chars, packs)` once at the start.
- Per pack: `QUERY_EMBEDDED(dim, model)` (or the terminal `QUERY_EMBED_FAILED(reason, model)` if the embed call raises); then `DENSE_RANKED(pack_name, candidate_count)`, `KEYWORD_RANKED(pack_name, candidate_count)`, `RESULTS_FUSED(pack_name, fused_count, top_m)`, `CONTEXT_BLOCK_BUILT(pack_name, pack_type, block_kind, chunk_count)`.
- `QUERY_UNANSWERED(reason)` if no pack is given, or every named pack is unbuilt/missing.
- `RETRIEVE_COMPLETE(block_count, trace_path, elapsed_seconds)` as the summary terminal.

### Invariants

- `DENSE_RANKED` and `KEYWORD_RANKED` precede `RESULTS_FUSED` for a pack (the v0.3 ordering constraint).
- `block_count` on `RETRIEVE_COMPLETE` equals the number of `CONTEXT_BLOCK_BUILT` emitted.
- `block_kind` is `KNOWLEDGE_CONTEXT` for `pack_type=knowledge`, `STYLE_CONTEXT` for `pack_type=style`.
- A pack whose query embed fails emits `QUERY_EMBED_FAILED` and builds no block for that pack; other packs still proceed.
- The vocabulary is not modified. `signals/0.1.json`, `0.2.json`, `0.3.json` unchanged.

---

## artifact contract

### Files added

- `stylerag/retrieval.py`:
  - `retrieve(pack_dirs, query, *, emit, embedder=None, trace_path="last_trace.json", dense_k=30, keyword_k=30, rrf_k=60, top_m=8) -> RetrieveResult`.
    - `pack_dirs`: a list of pack directories (each holds `pack.db` + `pack.json`); the server/CLI resolves names to dirs via `registry.json`, so this function takes dirs.
    - For each pack: read `pack.json` for `pack_type` and `embedding.{adapter,model}`. Build the query embedder: if `embedder` is given (tests), use it for every pack; else construct one from the pack's recorded adapter+model via the `embedding.py` factory, so the query is embedded with the model that built the pack (spec §5.1).
    - Dense: `SELECT rowid, distance FROM vec_chunks WHERE embedding MATCH ? ORDER BY distance LIMIT ?` (verify the exact sqlite-vec 0.1.9 KNN form — `LIMIT` vs `AND k = ?` — and record it in `WORKING_AGREEMENT.md`); rank ascending by distance, 1..N.
    - Keyword: `SELECT rowid, bm25(fts_chunks) AS s FROM fts_chunks WHERE fts_chunks MATCH ? ORDER BY s LIMIT ?`; rank ascending by bm25, 1..N. **Escape the query for FTS5** — a raw user query with a hyphen, quote, or FTS operator breaks `MATCH`; wrap terms safely (e.g. quote each token) and record the rule in `WORKING_AGREEMENT.md`.
    - Fuse (RRF): for every chunk id in either list, `score = Σ 1/(rrf_k + rank)`; sort by score descending; keep `top_m`.
    - Fetch: `SELECT c.id, c.text, c.section, c.kind, s.rel_path FROM chunks c JOIN sources s ON c.source_id=s.id WHERE c.id IN (…)`, preserving fused order.
    - Write `last_trace.json` at `trace_path`: `{ query, packs: [ { pack_name, dense: [{id,rank,distance}], keyword: [{id,rank,bm25}], fused: [{id,score}], returned: [ids] } ] }`. Overwrite.
    - `RetrieveResult` carries `.blocks: list[str]` (the assembled block text, in pack order) and `.packs: list[PackResult]` (pack_name, pack_type, block_kind, and the fetched rows with score). The server (sprint 012) joins `.blocks`.
  - The trace writer may live in this module; no separate `trace.py` this sprint.
- `stylerag/blocks.py`:
  - `build_block(pack_name, pack_type, rows, *, profile=None) -> (block_kind, text)` assembling the spec §5 formats:
    - knowledge: header `KNOWLEDGE_CONTEXT (pack: <name>)`, the instruction line, then `[n] <rel_path> > <section>` + chunk text per row.
    - style: header `STYLE_CONTEXT (pack: <name>)`, its instruction line, the `profile` text if present, then `Examples:` with `[n] <chunk text>`.
  - A style pack has no generated profile yet (spec §6 profile generation is a later sprint). When `profile` is absent, omit the profile paragraph and keep the examples; do not fabricate a profile. Record this in the module docstring.

### Files modified

- `WORKING_AGREEMENT.md` — extend the sqlite-vec bridge note with the verified KNN query form; extend/add the FTS5 note with the bm25 query and the MATCH-escaping rule; register `retrieval.py` and `blocks.py` canonical homes.

### Content assertions

- `retrieval.py` defines `retrieve` with the RRF fusion (`1/(rrf_k+rank)`, `rrf_k=60`, `top_m=8` defaults) and writes `last_trace.json`.
- `blocks.py` produces the two block kinds with the spec headers and instruction lines.
- No new tag in any `signals/*.json` (grep: the file set and tag count unchanged from v0.3's 33).

### Command exit codes

- `.venv/bin/python -m pytest tests/test_retrieval.py -v` returns 0 (the real-Ollama test skips if Ollama is absent).
- `.venv/bin/python -m pytest -k "not kleppmann and not real_ollama and not through_real"` returns 0.

---

## observation contract

### Deterministic (always runs; stub embedder, no network)

- Build a small knowledge pack and a small style pack with `StubEmbedder` (fixed per-text vectors chosen so the dense ranking is known) over a handful of chunks with known `rel_path`/`section`. Then `retrieve(query, [knowledge_dir, style_dir])` with the same stub. Assert:
  - the trace order: `QUERY_RECEIVED`, then per pack `QUERY_EMBEDDED` → `DENSE_RANKED` → `KEYWORD_RANKED` → `RESULTS_FUSED` → `CONTEXT_BLOCK_BUILT`, then `RETRIEVE_COMPLETE`.
  - the returned ids equal the hand-computed RRF top-`top_m` for the stub vectors and the bm25 of the known text.
  - `last_trace.json` exists at `trace_path` and holds both packs' dense/keyword ids+ranks, fused scores, and returned ids.
  - one block has `block_kind=KNOWLEDGE_CONTEXT` and the `KNOWLEDGE_CONTEXT (pack: …)` header with `[1] <rel_path> > <section>` lines; the other has `STYLE_CONTEXT` with `Examples:`. The two are separate strings. `RETRIEVE_COMPLETE.block_count == 2`.
- The knowledge/style split (spec §8, minus page): the same query against both packs yields one `KNOWLEDGE_CONTEXT` and one separate `STYLE_CONTEXT` block — assert both kinds present and distinct.
- Error paths: `retrieve(query, [])` (or a dir with no `pack.db`) emits `QUERY_UNANSWERED` and returns no blocks; an embedder whose `__call__` raises emits `QUERY_EMBED_FAILED(model=…)` for that pack and still completes the run.

### Integration (skip if Ollama absent)

- Build a small real pack (a few short `.txt`/`.md` files, not the Kleppmann book — keep it fast) through a real `OllamaEmbedder` with an installed model (`embeddinggemma-2` is present; the dim comes from the embedder). Retrieve a query containing a term that appears in exactly one chunk. Assert that chunk's id is in `last_trace.json`'s `returned` for the pack and its text is in the `KNOWLEDGE_CONTEXT` block. This proves dense+keyword+RRF+fetch over real vectors end to end, without a 20-minute build.

---

## done criteria

`retrieve` runs dense + keyword + RRF over a built pack, assembles the correct separate `KNOWLEDGE_CONTEXT`/`STYLE_CONTEXT` block per pack type with `rel_path > section` provenance, writes `last_trace.json`, and emits the full retrieve trace with no new tags. The deterministic test pins the RRF ordering and the knowledge/style split; a real-Ollama test returns the chunk holding a known term. The suite passes.

---

## notes

- Verify the sqlite-vec 0.1.9 KNN query form before coding the dense step — the `MATCH ... ORDER BY distance LIMIT k` vs `AND k = ?` detail is version-specific; read the installed `sqlite_vec` and a quick runtime check, and record the verified form.
- FTS5 `MATCH` with a raw user string is a real break risk — escape it. A query like `the C-store design` or one with a stray quote must not raise; it must degrade to a keyword search over the tokens.
- Do not build the MCP server, the `knowledge`/`style` prompts, session state, the figure resource, `stylerag inspect last`, `stylerag packs`, the style-profile generator (spec §6), or a `page` column here. Each is its own sprint. One concept: the `retrieve` operation and its two blocks.
- Keep the deterministic test VLM-free and network-free; keep the real test small and fast.

---

## self-review checklist

- [x] Scope is one concept: the `retrieve` operation (dense+keyword+RRF+fetch) and its two context blocks, with the trace.
- [x] `context_files` covers spec §5/§7, the v0.3 retrieve tags, the schema, embedding, and the bridge notes.
- [x] Signal contract uses only existing v0.3 tags; the retrieve_run order and `block_count` invariant are stated.
- [x] Artifact contract is gradable: the RRF defaults, the two block formats, `last_trace.json`, the no-new-tag grep, the two pytest exit codes.
- [x] Observation contract: the RRF ordering and the knowledge/style split proven deterministically with a stub; a real-Ollama retrieve proves the end-to-end path; error paths covered.
- [x] Page provenance explicitly deferred with the drift entry cited; no `page` column added.
- [x] Sprint sweet spot: `retrieval.py` + `blocks.py` (+ the bridge-note edits and one test file); two logic modules for one operation.
