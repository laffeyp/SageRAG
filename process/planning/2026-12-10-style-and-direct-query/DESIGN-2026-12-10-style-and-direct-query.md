# DESIGN — the transform between retrieval and use

*2026-12-10. StyleRAG serves raw retrieved chunks. The work here is the step between retrieving and using: translate the retrieved material into the form its use needs, route it to the right place in a prompt, and let a person query a pack directly. This reopens the 2026-12-05 decision that shelved style packs (`LOG.md`).*

---

## What StyleRAG does now, and what it skips

`retrieve` fetches chunks, reranks them, and `blocks.py` pastes them verbatim into one block with a one-line instruction and citations. `server.py` joins every pack's block into one string. There is no step between retrieval and the prompt. The retrieved material is used in exactly one shape — raw chunks — whatever it is and whatever it is for.

The field's effort sits in that missing step, called post-retrieval processing: rerank, then **compress** or rewrite the context ([RAG survey, arXiv 2312.10997](https://www.rivista.ai/wp-content/uploads/2025/09/2312.10997v5.pdf)). Related methods: HyDE retrieves against a drafted answer (Gao 2022); contextual retrieval rewrites each chunk with its surrounding context before indexing (Anthropic: top-20 retrieval failures down 49%, 67% with reranking); query-conditioned compression ([arXiv 2602.15856](https://arxiv.org/pdf/2602.15856)).

## The design

**1. The transform is a function of what the pack is.**

- A **knowledge** pack returns cited fact, compressed to what the query needs, to be asserted from. It is reference material.
- A **style** pack returns a voice to write in, never to quote. Its transform runs at build time: the exemplars are analyzed into a description of the voice and stored in the pack (the dormant profile; register analysis beats showing examples alone — [arXiv 2505.00679](https://arxiv.org/html/2505.00679v1)). Retrieval serves that description plus a representative sample of exemplars. It does not rank exemplars by the query's topic — voice is topic-independent, which is the 2026-12-05 finding and the reason query-ranked style chunks fail ([Xiao et al., EMNLP 2021](https://aclanthology.org/2021.emnlp-main.195); [arXiv 2310.14503](https://arxiv.org/pdf/2310.14503)).

**2. The result is routed, not flattened.** `retrieve` returns one labeled part per pack — `knowledge` or `style` — instead of one joined string, so a consuming client places knowledge in its grounding section and style in its system/voice section. The role and its how-to-use line ride on each part. The server labels and separates; the host does the placement.

**3. A pack is queryable on its own.** `stylerag query <pack> "<question>"` runs the served path and prints the cited result; `stylerag query <pack>` with no question opens a short read loop over the pack. The runtime calls no model — it returns the pack's own passages, cited. The only generation is the build-time voice analysis in (1), which never runs at query time, so the spec's "the server never generates" holds. Retrieval exposed as a tool, including over MCP, is the current default ([Microsoft](https://learn.microsoft.com/azure/architecture/ai-ml/guide/rag/rag-agentic); [DZone](https://dzone.com/articles/agentic-rag-mcp)); this adds the direct, standalone path beside it.

## Build order

1. **Routed retrieval.** `retrieve` returns separate, role-labeled parts per pack; the server stops joining; the README says how a client places each. No generation.
2. **`stylerag query` and its read loop** over the served path. No generation.
3. **The style pack, un-shelved.** A pack carries a human description and hand-picked exemplars; a build-time step analyzes the exemplars into a voice description; retrieval serves the description plus a representative sample, not query-ranked chunks.
4. **Knowledge compression.** A post-retrieval compression step so a knowledge pack returns what the query needs, not whole chunks.

Each lands with a real-backend test against a built pack, measured on the held-out set, not asserted.
