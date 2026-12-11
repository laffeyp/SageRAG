# StyleRAG — productionization plan

*Written 2026-12-09. This is the roadmap the 2026-12-09 postmortem found missing: the whole path from the current state to a working, professionally made RAG system, laid out before execution rather than improvised sprint by sprint. It is grounded in the founding spec (`stylerag-spec-round-2.md`), the design (`stylerag-productionization-design.md`) and its review, and the state on disk as of this date. The design states what StyleRAG should be; this plan states what is left to build and in what order.*

*Scope note: productionization is the only goal. Style packs stay shelved (2026-12-05 user decision). "Professional" here means the knowledge pack, served over MCP, measured honestly, tested for real, and documented well enough for a new user to install and run.*

---

## A — where the project stands

The plumbing is built. The product is not yet good, not yet tested for real, and not yet documented.

**Built and verified (sprints 015–020).** The project is under git with durable, git-ignored `corpora/` and `packs/` (015). A checked-in `corpus.json` lists five packs and eighteen documents, and `stylerag fetch` restores and sha256-verifies them (016). The MCP server constructs the cross-encoder reranker and the refusal floor and passes them into `retrieve`, proven through a real `ClientSession` (017). A build syncs a pack to its source directory — a new file is embedded, a changed file re-embedded, a vanished file's chunk and vector rows deleted — with a `UNIQUE(rel_path)` ledger and the `SOURCE_REMOVED` tag (018). `pip install .` yields a working `stylerag` console script with the vocabulary shipped as package data (019). A held-out question set and a metric harness score recall@k, MRR, and nDCG against a real pack and record the numbers (020).

**The extraction core is genuinely good, and predates the restart.** OCR runs only on a near-empty text layer, not every page. Tables are lifted into atomic `kind="table"` chunks. Decorative pictures are dropped before captioning. Page provenance is a binary-searched offset list. The embedder is Qwen3-Embedding-0.6B; the reranker is `bge-reranker-v2-m3`, in-process.

**What is wrong, stated plainly:**

1. **Retrieval quality is poor and barely measured.** On the one pack that is built — `writing-focus`, three books — eight in-corpus questions give recall@1 0.125, recall@3 0.625, recall@5 0.75, MRR 0.344 (`eval/metrics.json`). Two of the eight answers never appear in the top ten. The reranker roughly doubles recall@5 (0.375 to 0.75), but from a low base. Eight questions on one small pack is a sanity check, not a measurement of a product.

2. **The tests are fake.** The suite passes 124 tests against stub embedders and mocked backends. Every real-backend test is gated off by default (`through_real`, `importorskip`, `skipif`); the string `rerank` appears in only two test files. A plain `pytest` run exercises no real model. Closing this was the entire point of the restart, and it is not done.

3. **Four of five packs do not exist on disk.** Only `writing-focus` is built. The ten-book `sw-arch` pack — the one where cross-book composition, figure retrieval, and clean out-of-corpus separation were observed — is not a durable artifact. The behaviors the product is supposed to have are currently unbuilt.

4. **There is no `stylerag remove`.** Removing a document works only by deleting its file from the source directory and rebuilding. The document-grain command the design promised (§1.5) is absent from the CLI.

5. **There is no README.** The tool installs and offers no written path from install to a served pack.

6. **Four tuning knobs are guesses.** `rerank_k` is 30, `rrf_k` is 60, the refusal floor shipped at an uncalibrated 0.1 (now defaulted off, settable per deployment), and the chunk budget is counted in OpenAI's `cl100k_base` while the embedder tokenizes as Qwen3. None is set from a trustworthy measurement.

---

## B — what "working and professional" means here

The plan is done when all of the following hold. The numeric targets are goals the quality stage drives toward; the exact thresholds are fixed once the grown question set exists, so the plan does not repeat the postmortem's shipped-guess mistake.

- **Measured quality on a real set, against the labels.** A held-out set of at least two hundred in-corpus pairs (built: 201), labeled from the corpus before any retrieval runs, across the `writing-focus` and `sw-arch` packs, with out-of-corpus questions per pack. Quality is measured against those labels with no model in the loop: document recall@k — a served chunk comes from the answer document — is the acceptance measure, exact-phrase recall@k is its strict lower bound, and the true answer-retrieval rate lies between. Target: document recall@5 at or above 0.85 per pack, the exact figure revisited once the content profiles land; MRR reported as a diagnostic.
- **Real tests.** `pytest` runs the served path against real backends across the observation axes (answer present, multi-source composition, refusal, figure and table retrieval, citation accuracy, the served block through a real MCP client). Removing the reranker fails the ranking test. An absent backend skips loudly. A stub cannot pass green.
- **All canonical packs built and durable.** Every pack in `corpus.json` is built into `packs/` with current extraction, so each has its table and figure chunks, and each `pack.json` records its model, dim, and counts.
- **The full CLI surface.** `add` at document grain and a `remove <pack> <doc>` verb, both exercised by a test.
- **Documentation.** A README that takes a new user from `pip install` to a served, queryable pack wired to an MCP client, stating the measured retrieval numbers and the per-query latency, and documenting the refusal-floor knob.
- **A stated, measured latency budget.** The per-query served latency, measured on the real packs, is recorded, and `rerank_k` is bounded by it rather than set to a flat number.

---

## The path, in dependency order

Measurement and tests come before quality work. The postmortem's deepest failure was tuning against a circular metric and trusting the result; nothing that changes retrieval is touched until the number it would move is trustworthy. Sprint numbers continue from 020. The old roadmap's sprint 021 ("real tests replace the stubs") is kept, renumbered 023, and two sprints are inserted ahead of it so it has real packs and a real set to test against.

### Stage 1 — make the measurement trustworthy

**021 — build all five canonical packs, durably.** [done 2026-12-10] Fetch and build `books`, `git`, `sw-arch`, `writing`, and `writing-focus` into `packs/` with the current extractor, so the table and figure chunks exist in every pack. Record each build's source count, chunk count by kind, model, and wall-clock. *Done when `packs/` holds all five, each `pack.json` records model and dim and counts, and `stylerag packs` lists them.*

**022 — grow the held-out question set.** [done 2026-12-10] 201 in-corpus pairs in `eval/questions-writing-focus.json` (25) and `eval/questions-sw-arch.json` (176), plus 12 out-of-corpus, each phrase verbatim from its book and absent from its question, generated by `eval/build_questions.py` and checked by `eval/check_questions.py`. The first honest numbers: `sw-arch` reranked recall@5 0.41, `writing-focus` 0.68 — far below target, which is stage 3's work.

### Stage 2 — the real test suite

**023 — real-backend tests replace the stubs** [pending] (the restart mandate; old roadmap 021). Convert the stub-gated suite to end-to-end tests against real backends across the observation axes in `plans/observation-plan.md`, scored on the grown set and the built packs: answer present, multi-source composition, refusal, figure and table retrieval, citation accuracy, and the served block through a real MCP client. Gate so an absent backend skips loudly and a stub cannot pass green. *Done when `pytest` is real-backend green, removing the reranker fails the ranking test, and removing a backend skips rather than passes.*

### Stage 3 — retrieval quality

Each sprint changes one lever, measures the delta on the grown set, and keeps the configuration that wins. Numbers are recorded in `eval/metrics.json` as found.

*Resequenced 2026-12-10 (see BLACKBOARD Decisions): the free candidate-pool sweep runs first (new 024), because the sprint-022 numbers show the reranker barely moves `sw-arch` recall — the mark of answer chunks missing from the pool — and a wider pool costs no rebuild, while the tokenizer fix needs a five-hour rebuild to measure. The tokenizer fix runs after, and only if the sweep shows first-stage recall already saturated.*

*Reframed 2026-12-10 (see BLACKBOARD Decisions): the sweep came back flat — pool size is not the lever. Stage 3 is no longer number-tuning. It is (a) measuring answer retrieval against the held-out labels with document recall@k — no model judges the output, because models are not judges and the labels are the ground truth — and (b) content profiles: a pack declares its text kind and the kind selects chunking parameters (prose 400, technical 700, code 200) from published defaults, replacing the fixed 800. The recalls confirm a profile on a representative pack; they do not search for a universal number. The tokenizer count folds into each profile. A larger embedder (Qwen3-4B/8B) stays the documented lever if recall stays low after profiling.*

**024 — candidate-pool sweep.** [done 2026-12-10, negative result] Vary `dense_k`, `keyword_k`, and `rerank_k` to test whether a wider first-stage pool reaches more answer chunks. Result: `sw-arch` recall@5 held at 0.409 from pool 30 to 100, `writing-focus` dipped, and the depth probe (`eval/depth.py`) found 86% of `sw-arch` answer chunks already within the top 200. Pool size is not the lever; keep `dense_k=30`. The ceiling is ranking and the metric, not retrieval breadth. Recorded in `eval/sweep.json`, `eval/depth.json`.

**025 — answer retrieval measured against the labels.** Exact-phrase recall@k credits one hand-picked chunk, a strict lower bound. Add document recall@k — whether a served chunk comes from the answer document — the looser ground-truth view; the true rate sits between. No model judges the output; the held-out labels are the oracle. *Done when `eval/metrics.json` carries phrase recall and document recall at 1/3/5 per pack, computed with no model call.*

**026 — content profiles.** A pack declares its text kind at `add`; the kind sets chunking from published defaults (prose 400 / overlap 0.15, technical 700 / 0.15, code 200 / 0.0), recorded in `pack.json`, overridable. This replaces the fixed 800-token budget. Rebuild the prose packs (`writing-focus`, `writing`) under the prose profile; `sw-arch` already sits near technical. Re-score against the labels (025). The Qwen3 token count folds into each profile here. *Done when the chunker takes a profile, `pack.json` records it, the prose packs are rebuilt at the prose profile, and the recalls before and after are recorded.*

**027 — larger embedder, only if still short.** If document recall@5 stays under target after the right profile, build a pack with Qwen3-Embedding-4B and weigh the recall gain against the build-time and query-latency cost. *Done when the target is met, or the 4B gain and its cost are recorded and a choice is made.*

### Stage 4 — the product surface

**028 — the document-grain CLI.** Add `stylerag remove <pack> <doc>`, triggering the existing per-source delete, and move `add` to document grain. *Done when a document is removed by command and a test shows its chunk and vector rows gone and the rest untouched.*

**029 — the README and the operational surface.** Write the README: install, add documents, build, serve, wire to an MCP client, the measured retrieval numbers, the per-query latency, and the refusal-floor knob. Add a test that exercises the served error paths (query-embed failure, missing pack). *Done when a new reader can go from `pip install` to a served query, and the error-path test passes.*

### Stage 5 — acceptance

**030 — the end-to-end acceptance pass.** One run on a clean install against the built packs that checks every B criterion: the measured numbers, the real-backend tests, the built packs, the full CLI, the README path, the latency budget. This is the phase-3-close integration sprint the kit's integration-sprint decision (2026-12-04) calls for. *Done when every B criterion is checked by this pass and the result is recorded.*

---

## Risks and open items

- **The target numbers may not be reachable with a 0.6B embedder on CPU-class hardware.** Stage 3 names the larger-embedder path; if it too falls short, the honest outcome is the best configuration found and its recorded numbers, not a tuned-to-fit result.
- **Reranking cost bounds `rerank_k`.** The reranker runs in-process; scoring a wide pool per pack inside an interactive MCP call is seconds, not milliseconds. The latency budget in stage 3 is the governing constraint, not a best-practice pool size copied from a GPU system.
- **The refusal floor is pack-specific.** Cross-encoder scores are not comparable across packs (sw-arch off-topic ~0.04, answers 0.46–0.86; writing-focus off-topic under 0.017, answers 0.02–0.6), so the floor stays opt-in and per-deployment, never a shipped global default.
- **Pack build cost.** The ten-book `sw-arch` pack took about 4.3 hours to build with OCR off. Stage 1's full rebuild is long-running and is run to completion in the foreground, not handed back partial.

---

## Sources

The design and review this plan executes, and the research behind their choices:

- `stylerag-productionization-design.md` — the target design, §1 (what StyleRAG is), §1.4 (the served retrieval path), §1.7 (honest evaluation), §3 (the ordered path), §4 (calibration items).
- `stylerag-productionization-review.md` — the verified critique: circular metrics discarded, packs out of git, the per-source delete, the missing `remove` command, the in-process rerank latency, the tokenizer mismatch.
- `eval/metrics.json` — the current measured numbers this plan sets out to improve.
