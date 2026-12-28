# DESIGN — the transform between retrieval and use

*2026-12-10. StyleRAG serves raw retrieved chunks. The work here is the step between retrieving and using: translate the retrieved material into the form its use needs, route it to the right place in a prompt, and let a person query a pack directly. This reopens the 2026-12-05 decision that shelved style packs (`BLACKBOARD.md`).*

---

## The type is a view, not a property of the texts

A collection of documents is raw material. Knowledge and style are two extractions over it, not two kinds of corpus. The knowledge build pulls cited fact; the style build pulls the voice. The same folder builds as either, or both — `packs/<name>.knowledge/` and `packs/<name>.style/` from one source dir. The only seam today is that `stylerag add` records one type per name, so building both views means two registry entries over the same directory. Nothing in the texts decides the type; the build mode does.

## What StyleRAG does now, and what it skips

`retrieve` fetches chunks, reranks them, and `blocks.py` pastes them verbatim into one block with a one-line instruction and citations. `server.py` joins every pack's block into one string. There is no step between retrieval and the prompt. The retrieved material is used in exactly one shape — raw chunks — whatever it is and whatever it is for.

The field's effort sits in that missing step, called post-retrieval processing: rerank, then **compress** or rewrite the context ([RAG survey, arXiv 2312.10997](https://www.rivista.ai/wp-content/uploads/2025/09/2312.10997v5.pdf)). Related methods: HyDE retrieves against a drafted answer (Gao 2022); contextual retrieval rewrites each chunk with its surrounding context before indexing (Anthropic: top-20 retrieval failures down 49%, 67% with reranking); query-conditioned compression ([arXiv 2602.15856](https://arxiv.org/pdf/2602.15856)).

## The design

**1. The transform is a function of what the pack is.**

- A **knowledge** pack returns cited fact, compressed to what the query needs, to be asserted from. It is reference material.
- A **style** pack returns a voice to write in, never to quote. Its transform runs at build time: the exemplars are analyzed into a description of the voice and stored in the pack (the dormant profile; register analysis beats showing examples alone — [arXiv 2505.00679](https://arxiv.org/html/2505.00679v1)). Retrieval serves that description plus a representative sample of exemplars. It does not rank exemplars by the query's topic — voice is topic-independent, which is the 2026-12-05 finding and the reason query-ranked style chunks fail ([Xiao et al., EMNLP 2021](https://aclanthology.org/2021.emnlp-main.195); [arXiv 2310.14503](https://arxiv.org/pdf/2310.14503)).

**2. The result is routed, not flattened.** `retrieve` returns one labeled part per pack — `knowledge` or `style` — instead of one joined string, so a consuming client places knowledge in its grounding section and style in its system/voice section. The role and its how-to-use line ride on each part. The server labels and separates; the host does the placement.

**3. A pack is queryable on its own.** `stylerag query <pack> "<question>"` runs the served path and prints the cited result; `stylerag query <pack>` with no question opens a short read loop over the pack. The runtime calls no model — it returns the pack's own passages, cited. The only generation is the build-time voice analysis in (1), which never runs at query time, so the spec's "the server never generates" holds. Retrieval exposed as a tool, including over MCP, is the current default ([Microsoft](https://learn.microsoft.com/azure/architecture/ai-ml/guide/rag/rag-agentic); [DZone](https://dzone.com/articles/agentic-rag-mcp)); this adds the direct, standalone path beside it.

## Three ways a host uses a pack

StyleRAG is the back end; the host decides how a pack's parts reach a model. Three patterns run over the same `retrieve` and `query` paths.

1. **Context hook on input.** The host intercepts the user's input, sends it to StyleRAG, collates the returned parts, and passes them to the model alongside the input. The model never decides to retrieve — retrieval runs every turn. This is traditional RAG.
2. **Retrieval tool.** The host gives the model a `retrieve` tool and the model calls it when it judges it needs context. This is the MCP server's current surface.
3. **Direct query.** A person, or a model handed it as a tool, queries a pack on its own — `stylerag query <pack> "<question>"` — and reads the cited passages back, with no generation in the loop. Useful standalone, and exposable to a model as a second tool beside `retrieve`.

The routed parts serve all three: in the hook the host places each part, as a tool the model receives them labeled, in a direct query a person reads them. Knowledge goes to grounding, style to the voice instruction, in every mode.

## Build order

1. **Routed retrieval.** `retrieve` returns separate, role-labeled parts per pack; the server stops joining; the README says how a client places each. No generation.
2. **`stylerag query` and its read loop** over the served path. No generation.
3. **The style pack, un-shelved.** A pack carries a human description and hand-picked exemplars; a build-time step analyzes the exemplars into a voice description; retrieval serves the description plus a representative sample, not query-ranked chunks.
4. **Knowledge compression.** A post-retrieval compression step so a knowledge pack returns what the query needs, not whole chunks. Extractive compression ships: Provence's method (Chirkova et al., NAVER, ICLR 2025) run on the `bge-reranker-v2-m3` already loaded — score each sentence against the query, keep those above a floor, never empty the chunk (`stylerag/compression.py`, off by default). The generative half — a query-focused brief, or cross-chunk synthesis — is deferred to research (`BLACKBOARD.md ## Open questions`); it needs a generator in the serving path.

Each lands with a real-backend test against a built pack, measured on the held-out set, not asserted.
