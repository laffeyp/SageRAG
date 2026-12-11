# Observation and eval plan — StyleRAG retrieval

*Written 2026-12-08, during the ten-book `sw-arch` build. This is the restart's "every test rewritten as an end-to-end verifiable test against real backends" made concrete. Each axis below becomes one such test, run against the real packs with the real Qwen3 embedder and the cross-encoder reranker — no stubs in the behavior path (the technique #48 lesson that started the restart).*

What this is **not**: single-passage recall@1 as the headline. That scores one narrow case and rewards returning one passage from one book. A multi-book pack's job is composition across sources; the harness must observe that, and the failure modes around it, not just "the known answer came back first."

---

## Packs under test

- **writing** — one document (Strunk, *Elements of Style*), 38 chunks. The single-document baseline.
- **writing-focus** — three documents (Strunk, Fowler *The King's English*, Quiller-Couch *On the Art of Writing*), 533 chunks. A focus pack, one subject.
- **sw-arch** — ten documents (design and architecture), building now. The broad pack: the composition and spread case.

Each is real end to end: real extraction, real Qwen3 embeddings, real captions where there are figures, served through dense + keyword + RRF + cross-encoder rerank.

---

## The axes to observe

Each: what it checks, how it is measured, the fixture it needs, the pass bar. Grading uses the three judgment layers (TECHNIQUES #42): a deterministic check where a fact decides it; signal-coverage against `last_trace.json`; an LLM-as-judge, from a model family disjoint from the embedder, where relevance is a judgment call.

1. **Answer presence (narrow factual).** Does the known answer passage come back, and at what rank. Measure recall@k and MRR. Fixture: query + a distinctive answer phrase + the source book, drawn from the book's own text. Pass: the answer in the top-k; rank 1 with the reranker on. (Prototyped; `tmp/eval.py`.)

2. **No-answer / out-of-corpus.** A query the pack does not cover must return nothing or only low scores — never a confident irrelevant passage. Measure: for a set of off-subject queries, the top rerank score stays below a threshold, or the block is empty. Fixture: off-subject query list per pack. Pass: no off-subject query yields a high-scored result. This needs a score threshold the retriever does not yet have; add one.

3. **Precision and dynamic cutoff.** Of the returned set, what fraction is relevant — and does the system return *fewer* when fewer are relevant, instead of a fixed eight. Measure: precision@k (judge-scored) and the count returned versus the count relevant. Fixture: a relevance judgment over the top-k per query. Pass: precision above a bar; the returned count tracks the relevant count once a score threshold is in.

4. **Multi-source composition (the broad-pack core).** For the ten-book pack, a query should draw from several books, and the set should shift query to query; no one book should dominate regardless of the question. Measure: distinct source books in the top-k per query; the distribution of books across a query set; the set-overlap between different queries. Fixture: a query set spanning concepts several books cover. Pass: broad queries spread across books; different queries surface different books; no book appears in every top-k.

5. **Tables and figure captions.** The captioning and table-serialization work exists so these become retrievable. Measure: a query aimed at a known diagram or table returns the `figure_caption` or `table` chunk. Fixture: queries tied to a specific figure/table in `sw-arch`, with the expected `kind`. Pass: the figure-caption / table chunk is retrieved. This axis has never been observed.

6. **The served block, not the rows.** The client consumes the assembled `KNOWLEDGE_CONTEXT` text. Measure: the block is well-formed, each `[n] file p.<page> > section` citation present, total tokens under a stated budget, no duplicate lines. Fixture: the block string from a real retrieve. Pass: well-formed, cited, within budget.

7. **Redundancy / facet coverage.** The top-k should cover different facets, not restate one idea from several books. Measure: pairwise similarity among the returned chunks (high similarity across the set is the failure). Fixture: the returned set. Pass: the set is not near-duplicates.

8. **Citation accuracy.** The returned (file, page, section) must point to where the passage actually is. Measure: locate the passage text in the source (pypdfium2 for PDFs, the file for text) and confirm the cited page/section matches — the check already run on one book, generalized. Pass: citations resolve to the real location.

9. **Paraphrase robustness.** Different phrasings of one question should find the same answer. Measure: a paraphrase group returns the same answer chunk across phrasings. Fixture: 2–3 phrasings per concept, grouped. Pass: consistent answer across the group.

10. **Latency.** A served query (embed + dense + keyword + rerank over the candidate pool) must stay usable. Measure: per-query wall time, reported separately. Fixture: the query set. Pass: a stated per-query budget.

---

## Fixtures

One question-set file per pack (JSON), each entry typed: `query`; and the ground truth for the axes it serves — `answer_phrase` + `book` + `page_range` (presence, citation); `expect_empty` (no-answer); `kind` = `table` | `figure_caption` (ingestion axes); `paraphrase_group` id. Ground truth is drawn from the books' own text, never from memory.

## The harness

One reproducible script. It runs each axis against a named pack with the real embedder and reranker, and writes a `metrics.json` snapshot (the data-science "metric snapshot as artifact" technique). It is gated so a stub cannot stand in: absent a real backend it skips loudly, never passes silently green. It reuses `last_trace.json` for the per-query dense/keyword/fused/returned ids and records the rerank scores.

## Instrumentation still owed

- `RESULTS_RERANKED` — a v0.5 vocabulary tag so the rerank stage shows in the trace (the stage currently fires no signal).
- A low-confidence / no-answer terminal if a score threshold is added (axis 2), so "the pack has no answer" is an observable event, not a silent empty block.
