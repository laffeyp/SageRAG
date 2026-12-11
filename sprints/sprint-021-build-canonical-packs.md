# Sprint 021 — build all five canonical packs, durably

---

```yaml
---
id: 021
status: closed
phase: 3
pass_kind: functional
---
```

---

## scope

Build every pack in `corpus.json` into `packs/` with the current extractor, so the behaviors the product is supposed to have exist as durable artifacts and the later sprints have real packs to test and measure against. Five packs, all `knowledge`: `writing-focus` and `writing` (Gutenberg text, fast), and `books`, `git`, `sw-arch` (PDF, captioned, long). Only `writing-focus` is built today; the ten-book `sw-arch` pack — where cross-book composition, figure retrieval, and out-of-corpus separation were observed — is not on disk at all.

Rebuilding with the current extractor is the point: the PDF packs gain the `kind="table"` chunks (sprint 018 extraction) and the OCR-as-fallback behavior (no per-page OCR) that the older ephemeral packs predate.

One concept: the canonical packs made durable. No change to build, retrieve, or serve — this sprint runs them.

Done when `packs/` holds all five pack directories, each with a `pack.db` and a `pack.json` recording its model, dim, and chunk counts, and `stylerag packs` lists all five.

---

## prerequisites

- 015–020. `corpora/` holds all five source sets (`fetch`, 016). The real Qwen3 embedder and the Docling extractor import; Ollama serves `qwen2.5vl:7b` for captioning.

## context_files

- `sdd-kit-3/AGENTS.md`.
- `stylerag-productionization-plan.md` — stage 1, sprint 021.
- `stylerag/cli.py` — `add <type> <dir> --name` and `build [name]`; `registry.json` maps `name -> {type, dir}`.
- `stylerag/build.py` — `build_pack`, the incremental in-place-vs-fresh path (sprint 018), the `build_run` trace.
- `corpus.json` — the five packs, their documents, and the `corpora/<name>/` directories.

---

## signal contract

### Emits

- No new tag. Each build fires the existing v0.5 `build_run` trace: `BUILD_STARTED`, `SOURCE_READ`/`SOURCE_EXTRACTED`/`SOURCE_CHUNKED` (and `FIGURE_CAPTIONED`/`FIGURE_UNCAPTIONED`/`FIGURE_SKIPPED` for the PDF packs), `EMBED_BATCH_REQUESTED`/`EMBED_BATCH_RETURNED`, `PACK_WRITTEN`, `BUILD_COMPLETE`. 34 tags, v0.5 unchanged.

### Invariants

- No `signals/*.json` change.
- Each pack built once; a second build with no source change embeds zero (the sprint-018 incremental path), so this sprint's builds are the fresh builds.

---

## artifact contract

### Files created

- `packs/books.knowledge/`, `packs/git.knowledge/`, `packs/sw-arch.knowledge/`, `packs/writing.knowledge/`, `packs/writing-focus.knowledge/` — each a `pack.db` and a `pack.json`. (These are git-ignored; they are durable artifacts, not committed bytes.)
- `registry.json` — all five packs registered to their `corpora/<name>/` directories.

### Content assertions

- `registry.json` holds five entries, each `type=knowledge` with an absolute `dir` under `corpora/`.
- Each `packs/<name>.knowledge/pack.db` exists with non-zero size; `chunks` row count equals `vec_chunks` row count and both are greater than zero.
- Each `pack.json` records `embedding.model` = the Qwen3 model, its `dim`, and a `chunk_count` greater than zero.
- The PDF packs (`books`, `sw-arch`) carry at least one `kind="figure_caption"` chunk; where a source has a table, at least one `kind="table"` chunk.

### Command exit codes

- `.venv/bin/python -m stylerag add knowledge corpora/<name> --name <name>` returns 0 for each unregistered pack.
- `.venv/bin/python -m stylerag build <name>` returns 0 for each pack (exit 2 only if a pack ends empty, which none should).
- `.venv/bin/python -m stylerag packs` lists all five and returns 0.

---

## observation contract

### Deterministic (fast, no long build)

- `add` registers the four missing packs; `registry.json` then holds five entries pointing at `corpora/`.
- The two text packs (`writing`, `writing-focus`) build to completion with real Qwen3 embeddings; each `pack.db` has `chunks == vec_chunks > 0`; `stylerag packs` lists them.

### Real (long; run to completion in the background, not handed back partial)

- `books`, `git`, and `sw-arch` build to completion through real Docling + Qwen3 + the `qwen2.5vl:7b` captioner. Recorded per pack: source count, chunk count by kind (`paragraph`/`table`/`figure_caption`/`code`), skipped sources, and wall-clock. `sw-arch` shows figure-caption chunks (the captioning work) and the ten books present in `chunks.rel_path`.

---

## done criteria

Five durable packs in `packs/`, each with a `pack.db` whose `chunks` and `vec_chunks` counts match and a `pack.json` recording model, dim, and counts; `registry.json` lists all five; `stylerag packs` lists all five; the PDF packs carry figure-caption and (where present) table chunks. The build facts per pack are recorded in the close entry.

---

## notes

- One GPU serializes the work: a 2026-12-08 run found that fanning books across processes adds no throughput, so the long PDF packs build sequentially in one background job (`books`, then `git`, then `sw-arch`) rather than in parallel, to avoid GPU and Ollama contention.
- The build reuses an existing `pack.db` in place only when `pack.json`'s model and dim match the current embedder (sprint 018); `writing-focus` was built with the current Qwen3 model, so its rebuild is incremental and fast, or a no-op if unchanged.
- Pro Git (`git`) rebuilds its upstream asset, so its pinned sha256 is the local copy (sprint 016 note); `fetch` is not re-run here, the source is already on disk.

---

## self-review checklist

- [x] Scope is one concept: the canonical packs made durable, built with the current extractor.
- [x] `context_files` covers the plan's sprint 021, the CLI add/build surface, the build trace, and the manifest.
- [x] Signal contract: emits the existing build trace; no vocabulary change.
- [x] Artifact contract is gradable: five pack directories, five registry entries, per-pack `chunks==vec_chunks>0`, model/dim/counts in `pack.json`, figure/table chunks in the PDF packs, three exit codes.
- [x] Observation contract present: a fast deterministic leg (register + the two text packs) and a long real leg (the three PDF packs built to completion with recorded facts).
- [x] Sprint sweet spot: no code change; the one concept is running the builds and recording their facts.
