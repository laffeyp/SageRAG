# Sprint 001 — pack.db schema

---

```yaml
---
id: 001
status: closed
phase: 1
pass_kind: bridge
---
```

---

## scope

Author `stylerag/schema.py`, the sole home for the `pack.db` schema (per `WORKING_AGREEMENT.md` canonical home registry). It exposes `connect(path) -> sqlite3.Connection` (opens a pack database with the `sqlite-vec` extension loaded) and `create_schema(conn, dim=768) -> None` (creates the five tables from spec §1: `sources`, `chunks`, the `vec_chunks` `vec0` virtual table, the `fts_chunks` FTS5 external-content table over `chunks`, and the style-only `meta(key, value)` table). Done when a fresh database built by `create_schema` accepts a chunk row plus its 768-dim vector, returns that row from a `sqlite-vec` KNN query, and matches it from an FTS5 query — all proven by `tests/test_schema.py`. This sprint emits no vocabulary signals; it is the storage contract every later sprint reads and writes.

---

## prerequisites

- Sprint 0 (vocabulary lock). `signals/0.1.json` is locked at v0.1.

---

## context_files

The builder reads these before authoring:

- `sdd-kit-3/AGENTS.md` (the working agreement — read in full).
- `stylerag-spec.md` §1 (pack on disk: `pack.json`, the `pack.db` tables DDL).
- `signals/0.1.json` (the locked vocabulary — this sprint emits none of it, but the schema's entities `Source`, `Chunk`, `Pack` are defined there).
- `BLACKBOARD.md ## Decisions` (project scope and the stack Decision: Python 3.11+, SQLite + `sqlite-vec` + FTS5).
- `WORKING_AGREEMENT.md` (canonical home registry; the External SDK bridge mappings section this sprint fills; strict validator-extras posture).

The builder may read more of the kit (`grammar/`, `TECHNIQUES.md`, the `example/`) but need not.

---

## bridge mapping (do this first — hard rule 32 / technique #46)

`sqlite-vec` and FTS5 are external surfaces with no bridge mapping yet. Before authoring `schema.py`, install `sqlite-vec`, verify its real API against the installed version (not from memory), and write two entries into `WORKING_AGREEMENT.md`'s "External SDK bridge mappings" section:

- **`sqlite-vec`**: how the extension loads into a `sqlite3` connection (`enable_load_extension`, the load call); the exact `vec0` virtual-table DDL for a `FLOAT[768]` column; and the verified KNN query form — settle whether it is `WHERE embedding MATCH :q ORDER BY distance LIMIT :k` or the `WHERE embedding MATCH :q AND k = :k` form, quoting what the installed version accepts.
- **SQLite FTS5**: the external-content DDL (`content='chunks'`, `content_rowid='id'`), how rows are populated into an external-content index (the manual `INSERT INTO fts_chunks(rowid, text)` or trigger approach), and the `bm25(fts_chunks)` scoring call.

Record adding `sqlite-vec` to the permitted-dependency list as an agent-resolved decision in the Signal Report (the stack Decision already names it, so this is confirmation, not a new approval).

---

## signal contract

### Emits

None. The schema module is infrastructure; no vocabulary tag fires at schema-creation time. The Signal Report's `signal_trace` is empty (a content/architecture sprint).

### Consumes

- `stylerag-spec.md` §1; `signals/0.1.json` (the `Source`/`Chunk` entities the tables realize).

### Invariants

- No out-of-vocabulary tags emitted (none are emitted at all).
- The table and column names match spec §1 DDL exactly (`sources`, `chunks`, `vec_chunks`, `fts_chunks`, `meta`; `vec_chunks` shares `chunks.id` as its rowid; `fts_chunks` is external-content over `chunks`).
- `signals/0.1.json` is not modified.

---

## artifact contract

### Files created

- `stylerag/schema.py`
- `stylerag/__init__.py` (empty, to make the package importable)
- `tests/test_schema.py`

### Files modified

- `WORKING_AGREEMENT.md` (the two bridge-mapping entries, replacing the "pending" notes for `sqlite-vec` and FTS5).

### Content assertions

- `stylerag/schema.py` defines `def connect(path)` and `def create_schema(conn, dim=768)`.
- After `create_schema(conn)`, a query of `sqlite_master` shows tables named `sources`, `chunks`, `vec_chunks`, `fts_chunks`, and `meta`.
- `vec_chunks` is a `vec0` virtual table whose embedding column holds 768-dimensional float vectors.
- `fts_chunks` is an `fts5` virtual table declared `content='chunks'`, `content_rowid='id'`.
- `WORKING_AGREEMENT.md` "External SDK bridge mappings" no longer says "pending" for `sqlite-vec` or FTS5; each carries the verified load mechanism, DDL, and query form.

### Command exit codes

- `python -m pytest tests/test_schema.py -v` returns 0.

---

## observation contract

`pass_kind: bridge` touching real extension behavior — the proof is that the two indexes actually work, not that the DDL string is present.

### Input fixtures

- A fresh temporary `pack.db` built by `create_schema`.
- One `sources` row; two `chunks` rows with distinct text; two 768-dim vectors inserted into `vec_chunks` at the chunks' ids.

### Expected behavior

- A `sqlite-vec` KNN query with a query vector close to chunk A's vector returns chunk A's id first (ascending distance).
- An FTS5 `MATCH` for a word present only in chunk B's text returns chunk B's id and not chunk A's.
- `bm25(fts_chunks)` returns a score for the matched row.

### Expected log substrings / signals

Not applicable (no logging or vocabulary signals in this sprint).

---

## done criteria

`stylerag/schema.py` creates the five-table `pack.db` schema from spec §1, the `sqlite-vec` KNN query and the FTS5 match both work against a real database, `tests/test_schema.py` passes, and the `sqlite-vec` and FTS5 bridge mappings are written into `WORKING_AGREEMENT.md`.

---

## notes

- The embedding dimension is fixed at build (spec §1, §4): default `dim=768` for `nomic-embed-text`. The DDL may hardcode 768 or parameterize it; if parameterized, 768 is the default.
- `vec_chunks` carries one row per chunk at the same rowid as `chunks.id` (spec §1 comment). The KNN query joins back to `chunks`/`sources` for `text`, `rel_path`, `section` — that join is the retrieval sprint's concern, not this one; this sprint only proves the vector round-trips.
- FTS5 external-content tables do not populate themselves; the bridge mapping must record how `fts_chunks` is kept in step with `chunks` (manual insert in the build pipeline, or triggers). The build-pipeline sprint will use whichever this mapping records.
- Do not author the build pipeline, chunker, embedder, or server here. One concept: the storage schema (hard rule 6).

---

## self-review checklist

- [x] Scope is concrete and bounded: one module plus its test, one concept (the storage schema), one verifiable property (the two indexes round-trip a vector and a word).
- [x] `context_files` covers what the builder must read; the SDK bridge mapping is required first and written into `WORKING_AGREEMENT.md`.
- [x] Signal contract's `Emits` is empty and that is correct (schema creation fires no vocabulary tag).
- [x] Artifact contract is gradable: content assertions are greppable; the one command is runnable.
- [x] Observation contract present: the KNN and FTS5 round-trips are the behavior proof.
- [x] Sprint sweet spot honored: `schema.py` + `test_schema.py` (plus the empty `__init__.py` and the bridge-mapping edit to `WORKING_AGREEMENT.md`), one concept.
