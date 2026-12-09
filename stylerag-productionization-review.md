# StyleRAG — review of the productionization design

*Written 2026-12-09. This reviews `stylerag-productionization-design.md` against the code in `stylerag/` and the state on disk. It confirms what the plan gets right, credits what is already built, and names where the plan is too kind to itself or sets an acceptance test that will not hold.*

---

## Verdict

The plan's diagnosis is correct and verified. Every divergence it lists in §2 is real on disk and in the code. Its ordering — persistence, then manifest, then incremental build, then the server pipeline, then packaging, then real evaluation — is the right order and should be adopted.

Three things in the plan are still false comfort. The retrieval quality numbers it leans on are circular and should be discarded, not grown. "Version-controlled" is the wrong home for the packs and the corpora. Two of its done-conditions will fail for reasons unrelated to correctness. And it omits a command the product's own promise requires: a way to remove a document.

---

## The diagnosis holds — confirmed against disk and code

**No persistence, and worse than stated (§1.1, §2).** There is no git in `/Users/peterlaffey/stylerag`. There is no `packs/`, no `corpora/`, no `registry.json` in the project. Every built pack sits in a Claude Code job scratch directory — `/Users/peterlaffey/.claude/jobs/61da5de4/tmp/run*/packs/` — or in `/private/tmp/sd/`. The source books live there too: Kleppmann, Clean Code, Design Patterns, Pro Git, ten software-architecture PDFs, and Elements of Style, all under `.claude/jobs/61da5de4/tmp/corpus*/`. One cache cleanup or one `rm` of that job and all four packs and every book are gone. The plan says "a job scratch directory that is deleted when the job ends"; the directory is live now, which is the only reason the packs still exist.

**Full rebuild, never incremental (§1.2).** `build.py:276` deletes the database on every run (`pack_path.unlink()`), and `build.py:165` hard-codes `sources_unchanged=0`. The docstring at `build.py:13` says so outright. The `sources` table carries a `content_hash` column (`schema.py:28`) and nothing reads it to skip. The `meta` table is created (`schema.py:62`) and never written. The hooks for incremental exist; the logic does not.

**The served path has no reranker and never refuses (§1.4).** `retrieve` defaults `reranker=None` (`retrieval.py:147`). The floor that is supposed to be the refusal only runs inside `if reranker is not None` (`retrieval.py:201`). The server calls `retrieve` with no reranker (`server.py:99`), so over MCP the product returns the fused order and cannot return the empty block. The reranker (`reranking.py`) and the floor are written and unreachable from the one path the product exposes.

**Not packaged (§1.6).** No `pyproject.toml`, no `setup.py`, no console script. The scratch eval scripts run it by `sys.path.insert(0, "/Users/peterlaffey/stylerag")`.

**The tests do not test the product (§1.7).** The string `rerank` appears in zero files under `tests/`. The reranker and the floor — the plan's own center of retrieval quality — have no test. Every real-backend test is gated: `through_real` (default-deselected), `importorskip("docling")`, `importorskip("sentence_transformers")`, or `skipif(not _ollama_has(...))`. A plain `pytest` run exercises stub embedders and mocked backends only. The user confirms: the tests are fake.

---

## What is genuinely built — and it is not prototype work

The plan says "the core is real." That is true, and it undersells the extraction.

`extraction.py` is production-grade. OCR runs only when `_pdf_needs_ocr` finds a near-empty text layer (`extraction.py:171`), sampling twelve pages with pypdfium2 and taking the no-OCR path below 50 chars/page — this is the fix that stops a 20-second-per-page OCR pass on a born-digital book. Tables are lifted out of the Markdown and carried as atomic `kind="table"` chunks (`extraction.py:101`, `_markdown_with_pages` subclasses Docling's serializer to catch the parts), so a table is one unit instead of prose the chunker would shred. Decorative pictures — logos, icons, barcodes, signatures — are dropped by Docling's classifier before captioning (`extraction.py:56`). Page provenance is a `(char_offset, page)` breakpoint list resolved by binary search (`extraction.py:86`). TableFormer runs in ACCURATE mode on purpose (`extraction.py:233`).

`chunking.py` is a clean pure function: heading-aware section paths, fence-aware heading detection, token-budgeted packing with overlap that never crosses a section boundary, and a hard-window split for an over-long sentence. The adapter seams — `Embedder`, `Extractor`, `Reranker`, `Captioner` — are small protocols with named defaults and lazy backend imports, so the modules import without torch. The signal instrumentation is thorough and strict (`signals.py:32` rejects undeclared payload fields).

The problem is not the core. It is that the core has never been packaged, persisted, served whole, or measured honestly.

---

## Where the plan is too kind to itself

**1. The quality numbers are circular; discard them, do not grow them.** The plan treats the evaluation as merely small — "six questions, grow toward a few hundred." The real defect is worse. The script that produced the numbers, `eval.py` in the job scratch dir, defines ground truth as a phrase "taken from the books' own text, seen in the retrieval output" — the labels were read off the system's output, then used to score the system. Three of the six answer-phrases are single stemmed tokens: `"leader"`, `"observer"`, `"responsibilit"`. Those match almost any chunk from the right book, so `rank_of_answer` scores a hit on topic alone. A recall@1 of 1.00 from this harness is not evidence the retrieval is good; it is evidence the test was fit to the output. The plan's §2 sentence "when all stages are invoked, produce good measured results" rests on this script and should be withdrawn until a held-out, independently-labeled set exists. Labels must be written from the questions and the corpus **before** a retrieval is run, by someone who has not seen the ranked output.

**2. The reranker floor of 0.1 is calibrated on that same circular run.** §1.4 and §4 cite "on-topic ≥0.45, off-topic ≤0.04" as observed separation. That observation came from the scratch eval with the circular labels. The floor is therefore tuned on nothing trustworthy. Keep the floor mechanism; treat 0.1 as a guess with no evidence behind it yet, not as "observed."

**3. "Version-controlled" is the wrong home for packs and corpora.** Step 1 says commit the code and put packs in "durable, version-controlled locations." The corpora are 180 MB of PDFs (one book is 28 MB); the three-book pack is 1,867 chunks of SQLite with 1024-dim vectors. Committing either into git bloats the repo permanently and no `no-deletions` rule can undo it. The plan's own step 2 resolves this and contradicts step 1: a checked-in manifest of URLs, with a fetch step that repopulates `corpora/`. So commit the manifest, not the bytes; keep `corpora/` and `packs/` durable but git-ignored (or on git-lfs if they must be versioned). Fix step 1 to say that, or the first `git add` is a mistake that stays in history.

**4. "pack.db byte-stable" is an unsound done-condition.** Step 3's acceptance test — adding one document "leaves the rest of `pack.db` byte-stable" — will fail even when the logic is perfect. SQLite rewrites page order, the freelist, and the FTS index on any write; two logically identical databases are routinely different byte-for-byte. Replace the criterion with a logical one: the unchanged sources' `chunks` rows and their vectors are unchanged (compare rows, not bytes), and `EMBED_BATCH_REQUESTED` counts exactly the changed source's chunks, zero on a no-change rebuild.

**5. Incremental delete is harder than "replace the chunks," and the plan skips the mechanism.** Removing or replacing a source means deleting that source's specific rowids from `vec_chunks` and `fts_chunks`, not the whole index. Today the code only ever does `INSERT INTO fts_chunks(fts_chunks) VALUES ('rebuild')` (`build.py:308`), a full rebuild, and never deletes a vector. `vec_chunks` is a `vec0` virtual table and `fts_chunks` is an external-content FTS5 table keyed to `chunks.id`; deleting a source's rows from both, in the right order, is the actual work of step 3 and needs its own test. The schema also has no unique constraint on `sources.rel_path`, which an incremental ledger needs to find the prior rows. Add it as a migration.

**6. The product promises removal and offers no command.** §1.1: a document "remains in that pack until the user explicitly removes it." There is no `stylerag remove` (`cli.py` has `add`, `build`, `packs`, `inspect`, `serve`). `add` registers a whole directory, not a document (`cli.py:66`), so the unit the user adds and would remove does not exist in the CLI. Persistence-with-removal needs a verb that marks a source removed and triggers the delete path from item 5. Add it to the plan explicitly.

**7. Reranking 100 passages in-process has a latency cost the plan does not budget.** §1.4 and §4 push `rerank_k` toward 100 on best-practice grounds. The reranker is `bge-reranker-v2-m3` running in-process through sentence-transformers (`reranking.py:33`), on CPU unless torch finds a GPU. Scoring 100 query-passage pairs per pack per query, inside an interactive MCP call, is seconds, not milliseconds. The plan cites "rerank 100, not 5" without noting that the cited systems rerank on a GPU or a hosted endpoint, which the design explicitly rejects (Ollama has no rerank endpoint, so it runs in-process). Set a per-query latency budget and let it bound `rerank_k`; 100 may be too wide for this deployment.

**8. Minor: chunk token counts use the wrong tokenizer.** `chunking.py:63` counts tokens with OpenAI's `cl100k_base` while the embedder is Qwen3 (`embedding.py:22`). The chunk-size budget is a proxy off the embedder's real tokenization. It is close enough to ship, but the 800-token knowledge target is not 800 Qwen tokens. Worth one line in the design so it is a known approximation, not an accident.

---

## The path — endorsed, with the corrections folded in

The plan's six-step order is right: the durable, persistent, incremental foundation must exist before the server and the tests mean anything. Adopt it with these changes:

- **Step 1:** commit code and a manifest only; `corpora/` and `packs/` durable but out of git (git-ignored, or lfs). Not "commit the packs."
- **Step 2:** the manifest is the unit of truth, listing per-document URLs; `add` gains a document-level grain so there is something to remove.
- **Step 3:** build the per-source delete from `vec_chunks` and `fts_chunks`, add a `UNIQUE(rel_path)` migration, add a `remove` command, and test incrementality logically — unchanged rows untouched, embed-batch count equal to the changed source's chunks — not by byte comparison.
- **Step 4:** the server constructs the reranker and the floor, with `rerank_k` bounded by a stated latency budget, not a flat 100.
- **Step 6:** before any number is trusted, write a held-out labeled set from the questions and corpus without looking at ranked output; the existing recall figures do not carry forward. A test must fail when the reranker is removed and skip loudly when a backend is absent, so a stub can never pass green.

The core StyleRAG was built — extraction, chunking, the retrieval stages, the adapters — is real and worth keeping. What was called a working product was a set of scratch scripts scoring a pack in a temp directory against labels copied from its own output. The plan sees most of this. Tightening the five points above makes it see all of it.
