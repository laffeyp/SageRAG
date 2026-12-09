# StyleRAG — productionization design

*Written 2026-12-09. This document states the design StyleRAG is meant to have, measures the current implementation against it, and gives the ordered path to close the gap. The design is primary. The current state is a divergence from it, not the baseline to patch. Every design choice below is grounded in the founding spec (`stylerag-spec-round-2.md`) and in researched best practice, cited inline.*

*Revised the same day against `stylerag-productionization-review.md`. Its findings were verified against the code and folded in: the earlier retrieval numbers are discarded as circular, the packs and corpora are kept out of git, the incremental build gains a per-source delete and a `remove` command, the byte-stable acceptance test is replaced with a logical one, and the in-process rerank latency and the tokenizer mismatch are named.*

---

## 1. What StyleRAG is

A user keeps a library of documents. StyleRAG turns that library into one or more **packs** — durable, searchable context stores — and serves them over MCP so any model can retrieve grounded, cited passages. A pack is built once and grows as documents are added; it is never thrown away. The server is the only way the product is used: if the server does not do a thing, the product does not do it.

Two properties are foundational and were the two most badly violated by the current implementation, so they come first.

### 1.1 Persistence — nothing is ever deleted or ephemeral

Source documents and built packs are permanent artifacts. A downloaded PDF stays. A built pack stays. Neither lives in a scratch or temporary directory. Both live in a durable location kept out of git: the corpora are ~180 MB of PDFs and a pack is SQLite with 1024-dim vectors, so committing the bytes bloats the repository permanently and no no-deletions rule can undo it. Git holds the code and a manifest of source URLs (§1.2, §3); the bytes are git-ignored and rebuilt from that manifest. A document added to a pack remains in that pack until the user explicitly removes it, through a `remove` command that exists for that purpose (§1.5, §3). Persistence is not an optimization — it is what makes a pack a thing that exists rather than a thing re-derived each run.

### 1.2 Incremental ingest — a build never rebuilds

Adding a document to a pack ingests that document and only that document. A build processes the new or changed sources and leaves the rest untouched. The mechanism is a content-hash ledger: each source's sha256 is recorded against a unique `rel_path`; on the next build, an unchanged source is skipped, a changed source has its old chunks replaced, and a removed source has its chunks deleted. Replacing or removing a source deletes that source's own rows from both the vector table and the keyword index — not a full index rebuild. This is the standard production pattern — LangChain's Indexing API keeps exactly such a record manager (a SQLite table keyed by source, with content hash and timestamp) so unchanged files are skipped and deletions are handled explicitly ([LangChain Indexing API](https://python.langchain.com/docs/how_to/indexing/); [incremental RAG indexing](https://pub.towardsai.net/building-a-production-ready-rag-system-with-incremental-indexing-ee42cfbfef7f)). Reported re-processing on an unchanged-heavy corpus drops to 10–15% of a full rebuild ([LiveVectorLake preprint](https://arxiv.org/html/2601.05270v1)). The founding spec already called for this ("Read bytes. Compute sha256. Unchanged hash skips re-ingest", §2 step 1); the implementation never built it and re-ingests everything every run. That is the divergence, not the design.

### 1.3 The pack

A pack is a directory: `pack.db` (SQLite with `sqlite-vec` vectors and an FTS5 keyword index), `pack.json` (its manifest — name, type, embedding model, chunk count, built_at, the ingestion engine), the stored figure images, and a profile for a style pack. Chunks carry provenance — source file, page, section, kind (paragraph, table, figure_caption, code). A pack holds three or more documents on one subject; a one-document pack is a special case for comparison, not the norm.

### 1.4 The retrieval pipeline — the served path, stated exactly

A query against a pack runs, in order:

1. **Embed the query** with the pack's own model, using that model's query instruction. Qwen3-Embedding is asymmetric: the query carries `Instruct: …\nQuery:`, the document does not.
2. **Dense search** — `sqlite-vec` KNN over the chunk vectors, top `dense_k` (30).
3. **Keyword search** — FTS5 `bm25` over the chunk text, top `keyword_k` (30), the query reduced to its content tokens (stopwords dropped).
4. **Fuse** the two ranked lists with Reciprocal Rank Fusion. RRF is chosen because it needs no score calibration; it rewards documents both retrievers agree on ([hybrid search and re-ranking](https://towardsdatascience.com/hybrid-search-and-re-ranking-in-production-rag)).
5. **Rerank** a wide fused candidate pool with a cross-encoder — the stage RRF cannot do, because it scores query and passage together. Best practice is to rerank a wide pool, not a handful ("rerank 50, not 5"); a 2026 system reranked the top 100 with `BAAI/bge-reranker-v2-m3` ([InfoQ hybrid retrieval](https://infoq.com/articles/vector-search-hybrid-retrieval-rag); [SemEval-2026 hybrid RAG](https://arxiv.org/pdf/2606.28352)). So `rerank_k` is wider than its current 30 — but those cited systems rerank on a GPU or a hosted endpoint, while StyleRAG runs `bge-reranker-v2-m3` in-process through sentence-transformers, on CPU unless torch finds a GPU (Ollama has no rerank endpoint, verified `/api/rerank` → 404 on 0.40.19). Scoring 100 query-passage pairs per pack inside an interactive MCP call is seconds, not milliseconds, so `rerank_k` is bounded by a stated per-query latency budget, not set to a flat 100.
6. **Threshold** — drop candidates below a rerank-score floor. A query the pack cannot answer clears nothing and returns an empty, explicit block; this is how the pack refuses. The floor is calibrated on real queries, biased high ([hybrid search and re-ranking](https://towardsdatascience.com/hybrid-search-and-re-ranking-in-production-rag)). The earlier "on-topic ≥0.45, off-topic ≤0.04" separation came from an eval whose labels were read off the system's own output (§1.7), so it is not evidence; 0.1 is a guess with nothing behind it yet, to be set once a held-out query set exists.
7. **Assemble** the top `top_m` into a cited `KNOWLEDGE_CONTEXT` block (`[n] file p.page > section`), or a `STYLE_CONTEXT` block for a style pack.

Steps 1–7 are the server's behavior. The reranker and the threshold are not optional add-ons measured in a script; they are stages of the one served path.

### 1.5 Interfaces and commands

Each model call sits behind a swappable adapter with a named default: `Extractor` (Docling for PDF/EPUB/DOCX/HTML, direct read for text), `Embedder` (Qwen3-Embedding), `Reranker` (bge-reranker-v2-m3, in-process), `Captioner` (a Qwen-VL on Ollama), `Generator` (style profiles). No backend is a hard dependency.

The CLI's grain is the document. `add` registers documents; `remove` marks a document removed and triggers the per-source delete of §1.2; `build`, `packs`, `inspect`, and `serve` follow. Today `add` registers a whole directory and there is no `remove`, so the unit the user adds and would remove does not yet exist — the design requires it to.

### 1.6 Packaging

StyleRAG is an installed package: a `pyproject.toml` pins its dependencies (`mcp<2`, `sentence-transformers`, `docling`, `pypdfium2`, `sqlite-vec`) and installs a `stylerag` console script. It runs with no `PYTHONPATH` manipulation.

### 1.7 Evaluation

Quality is measured by a labeled query set against the real built packs, not by eyeballing output and not with stubs in the path. Retrieval is scored by recall@k, MRR, and nDCG ([RAG evaluation metrics](https://dev.to/dublecc/rag-evaluation-metrics-guide-2026-faithfulness-context-precision-and-how-to-score-a-pipeline-46gi)); because those measure topical relevance and not whether the passage answers the question, an LLM-as-judge, from a model family disjoint from the embedder, scores answer utility, which correlates better with end-to-end quality ([systematic review of RAG](https://arxiv.org/pdf/2507.18910)).

The labels are written from the questions and the corpus **before** any retrieval runs, by someone who has not seen the ranked output, and grown toward a few hundred pairs (validating retrieval metrics is advised at 200–300 pairs; [RAG evaluation metrics](https://dev.to/dublecc/rag-evaluation-metrics-guide-2026-faithfulness-context-precision-and-how-to-score-a-pipeline-46gi)). The existing six-question eval violates this and is discarded, not grown: its answer phrases were read off the retrieval output and three are single stemmed tokens (`leader`, `responsibilit`, `observer`), which match almost any chunk from the right book, so its recall@1 of 1.00 scored topic, not answer. No-answer / abstention has no standard metric ([same]), so StyleRAG defines its own: an out-of-corpus query must return the empty block. The observation axes are in `plans/observation-plan.md`.

---

## 2. Where the implementation diverged

Measured against §1, as of 2026-12-09, verified against the code and the disk:

- **Ephemeral, not persistent (§1.1).** Every pack and every downloaded PDF lives in a job scratch directory (`/Users/peterlaffey/.claude/jobs/61da5de4/tmp/…`) or `/private/tmp/sd/`. There is no git in the project, no `packs/`, no `corpora/`, no registry of durable artifacts. Deleting the job destroys all four built packs and every book — Kleppmann, Clean Code, Design Patterns, Pro Git, the ten architecture PDFs, Elements of Style. The directory is live now; that is the only reason the packs still exist. Violates the foundation.
- **Full rebuild, not incremental (§1.2).** `build_pack` re-ingests every source every run and the docstring says so (`build.py:13`, `sources_unchanged` always 0); the database is deleted and recreated each build. The `sources` table carries a `content_hash` column that nothing reads, has no `UNIQUE(rel_path)` for a ledger to key on, and the `meta` table is created and never written (`schema.py`). The only index maintenance is a full FTS `rebuild`; there is no per-source delete from `vec_chunks` or `fts_chunks`. The hooks exist; the logic does not. Violates the foundation.
- **The pipeline is not in the server (§1.4).** `retrieve` defaults `reranker=None` and the refusal floor runs only inside `if reranker is not None`; `server.py` calls `retrieve` with no reranker, so over MCP the product returns the fused order and cannot return the empty block. The reranker and the floor are written and unreachable from the one path the product exposes. The recall@1 1.00 and the refusals were produced by a scratch script passing the reranker by hand — and that script's labels were circular (§1.7).
- **No way to remove a document (§1.5).** `cli.py` has `add`, `build`, `packs`, `inspect`, `serve` — no `remove`. `add` registers a whole directory, not a document, so the unit a user would remove does not exist in the CLI.
- **Not packaged (§1.6).** No `pyproject.toml`, no console script; scratch scripts run it by `sys.path.insert(0, …)`.
- **No real tests (§1.7).** The 108 passing tests use stub embedders and mocked backends; the string `rerank` appears in no test. Every real-backend test is gated (`through_real` default-deselected, `importorskip`, `skipif`), so a plain `pytest` exercises stubs only. This is the gap the restart existed to close and has not.
- **Partial, uneven packs.** Table chunks and the OCR-fallback fix exist in code but the built packs predate them, so no pack has table chunks and the three-book pack was built with OCR running on every page.

What does work, and it is not prototype-grade: extraction is production-quality — OCR runs only when `_pdf_needs_ocr` finds a near-empty text layer (the fix that stops a 20-second-per-page pass on a born-digital book), tables are lifted into atomic `kind="table"` chunks, decorative pictures are dropped before captioning, page provenance is a binary-searched offset list, and TableFormer runs ACCURATE on purpose. Chunking is a clean pure function with section-aware packing. The adapters are small protocols with named defaults and lazy imports. The core is real; its packaging, persistence, whole-pipeline serving, honest measurement, and testing are not.

---

## 3. The path to the design

Ordered by dependency. Each step is done only when its test passes. The order makes the durable, persistent, incremental foundation exist first; the server and the tests build on it.

1. **Version control and a durable home.** `git init`; commit the code and a manifest only. `corpora/` for source documents and `packs/` for built packs are durable but git-ignored — their bytes never enter history. Done when `git status` is clean, `.gitignore` excludes `corpora/` and `packs/`, and nothing the project depends on lives under a scratch or job directory.

2. **Corpus manifest, at document grain.** A checked-in manifest lists each pack, its documents, and each document's source URL. A fetch step populates `corpora/` from it. `add` registers documents, not only a directory, so there is a unit to remove later. Documents are additive and permanent; the manifest only grows. Done when `corpora/` can be repopulated from the manifest and an added entry fetches only the new document.

3. **Incremental, persistent build, with per-source delete and a `remove` command.** Add a `UNIQUE(rel_path)` migration so the ledger can key on it. Implement the content-hash skip: `build` ingests only new or changed sources (`SOURCE_UNCHANGED` for the rest). Replacing or removing a source deletes that source's own rowids from `vec_chunks` (a `vec0` table) and `fts_chunks` (external-content FTS5 keyed to `chunks.id`), in the right order — not the current full-index `rebuild`. Add a `stylerag remove` that marks a source removed and triggers that delete. The pack is updated in place, never rebuilt or deleted. Done by a logical check, not a byte check — SQLite rewrites page order and the freelist on any write, so two equivalent databases differ byte-for-byte: the unchanged sources' `chunks` rows and their vectors are identical before and after, `EMBED_BATCH_REQUESTED` counts exactly the changed source's chunks, and a second build with no changes embeds zero.

4. **The full retrieval pipeline in the server.** `server.py` constructs the reranker and passes it, with the threshold and an `rerank_k` bounded by a stated per-query latency budget (not a flat 100), into `retrieve`. Done when a real MCP client gets the reranked top passage for an on-topic query and the empty block for an off-topic one — through the server.

5. **Packaging.** A `pyproject.toml` with pinned dependencies and a `stylerag` console script. Done when `pip install .` into a clean venv lets `stylerag add`, `build`, `remove`, and `serve` run with no `PYTHONPATH`.

6. **Real evaluation as the test suite.** Replace the stub suite with end-to-end tests against real backends, over a held-out labeled query set written from the questions and corpus before any retrieval runs — the existing recall figures are circular and do not carry forward — grown toward a few hundred pairs, scoring the observation-plan axes: answer present, multi-source composition, refusal, figure and table retrieval, citation accuracy, the served block via a real MCP client. Gated so a stub cannot pass green. Done when `pytest` passes against a real built pack, removing the reranker fails the ranking test, and removing a backend skips loudly rather than passing.

---

## 4. Open and calibration items

- The reranker-score floor of 0.1 has no evidence behind it yet; the separation it was read from came from the circular eval. Set it from a held-out query set.
- `rerank_k` is 30; widen it, but bound it by a per-query latency budget — the reranker runs in-process on CPU, and 100 pairs per pack is seconds, not milliseconds.
- The evaluation query set is six circular questions; discard the numbers and build a held-out, independently-labeled set before trusting any figure.
- RRF `rrf_k` default 60 flattens ranking; with a reranker downstream the fusion constant matters less, but confirm on the real set.
- Chunk token counts use OpenAI's `cl100k_base` (`chunking.py`) while the embedder is Qwen3, so the 800-token chunk budget is a proxy off a different tokenizer, not 800 Qwen tokens — a known approximation, not an accident.
- A `RESULTS_RERANKED` signal tag (v0.5 vocabulary) so the rerank stage is traced.

---

## Sources

- LangChain Indexing API (record manager, content-hash skip, deletion cleanup): https://python.langchain.com/docs/how_to/indexing/
- Incremental RAG indexing (content hash, replace-on-change): https://pub.towardsai.net/building-a-production-ready-rag-system-with-incremental-indexing-ee42cfbfef7f
- LiveVectorLake (versioned vector store, re-processing savings): https://arxiv.org/html/2601.05270v1
- Hybrid search and re-ranking in production RAG (RRF, rerank wide, threshold bias-high): https://towardsdatascience.com/hybrid-search-and-re-ranking-in-production-rag
- Vector search / hybrid retrieval ("rerank 50, not 5"): https://infoq.com/articles/vector-search-hybrid-retrieval-rag
- SemEval-2026 hybrid RAG (RRF top-200 → rerank top-100 with bge-reranker-v2-m3): https://arxiv.org/pdf/2606.28352
- RAG evaluation metrics guide 2026 (recall@k, MRR, nDCG; label 200–300 pairs; no-answer gap): https://dev.to/dublecc/rag-evaluation-metrics-guide-2026-faithfulness-context-precision-and-how-to-score-a-pipeline-46gi
- Systematic review of RAG (LLM-judge correlates better than retrieval metrics alone): https://arxiv.org/pdf/2507.18910
