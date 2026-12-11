# StyleRAG

StyleRAG turns a folder of documents into a durable, searchable **pack** and serves it over MCP, so any tool-using model can retrieve grounded, cited passages from your own library. A pack is built once and grows as documents are added; it is never thrown away. The server is the product: it embeds the query, runs hybrid search with a cross-encoder reranker, and returns a cited context block.

## What it does

- Ingests PDF, EPUB, DOCX, HTML (via Docling) and plain text. Tables become their own chunks; figures are captioned by a vision model and made searchable; every chunk carries its source file, page, and section.
- Builds a `pack.db` — SQLite with `sqlite-vec` dense vectors and an FTS5 keyword index — plus a `pack.json` manifest.
- Retrieves with dense KNN + BM25 fused by Reciprocal Rank Fusion, then reranked by a cross-encoder, and cites each passage as `[n] file p.page > section`.
- Serves one `retrieve` tool over an MCP stdio server.

## Requirements

- Python 3.11+ from Homebrew (the stock macOS and python.org builds cannot load the `sqlite-vec` extension).
- The embedder and reranker run in-process through `sentence-transformers` (pulls torch). The default embedder is Qwen3-Embedding-0.6B; the reranker is `bge-reranker-v2-m3`.
- Ollama is needed only to caption figures in PDFs (default model `qwen2.5vl:7b`); text-only packs do not need it.

## Install

```
python -m venv .venv
.venv/bin/pip install .
```

This installs the `stylerag` console script. It runs from the directory you invoke it in: `registry.json`, `corpora/`, and `packs/` live in the current directory.

## Use it

```
# register a folder of documents as a pack, naming its text kind
stylerag add knowledge corpora/my-books --name my-books --profile technical

# or add a single document; it is copied into the pack's folder
stylerag add knowledge paper.pdf --name my-books --profile technical

# build (or rebuild) the pack
stylerag build my-books

# list built packs
stylerag packs

# drop one document from a pack
stylerag remove my-books paper.pdf

# inspect the last retrieve trace
stylerag inspect last

# serve over MCP stdio (stdout is the protocol; do not print to it)
stylerag serve
```

`--profile` sets the chunking for the text kind, from published defaults: `prose` (400-token chunks), `technical` (700), `code` (200). The default is `technical`. The chunk budget is counted in the embedder's own tokenizer.

### Wire it to an MCP client

Configure your MCP client to launch `stylerag serve` as a stdio server. It exposes one tool, `retrieve(query, packs)`, which returns a `KNOWLEDGE_CONTEXT` block of cited passages. The runtime server never generates text; it embeds the query and retrieves.

## Measured retrieval

On a held-out set of 201 questions labeled from the sources before any retrieval ran (`eval/questions-*.json`), scored by `eval/run.py` with the real embedder and reranker:

| pack | document recall@5 | phrase recall@5 |
|---|---|---|
| sw-arch (10 architecture books, 6,244 chunks) | 0.98 | 0.41 |
| writing-focus (3 writing books, 1,125 chunks) | 0.96 | 0.64 |

Document recall@5 is the share of questions whose answer document appears in the served top five; it is the acceptance measure. Phrase recall@5 is the stricter lower bound — the share where the one hand-picked answer phrase lands in the top five — and it understates quality, because a relevant chunk without that exact phrase does not count. The true answer-retrieval rate lies between the two.

Per-query served latency on the ten-book pack is about 1.9 seconds (warm; Qwen3-Embedding-0.6B plus the bge reranker scoring 30 passages, on Apple MPS). Reranking is the cost; it runs in-process, so this is seconds, not milliseconds.

## The refusal floor

The server can drop passages below a rerank-score floor and return an empty block when nothing clears it. The floor is **off by default**: cross-encoder scores are not comparable across packs, so no single cutoff is correct. A deployment that has measured its own packs sets a floor; otherwise the server returns the ranked passages and the calling model judges relevance.

## Reproducing the corpus

`corpus.json` lists each pack's documents and their source URLs with sha256. `stylerag fetch` restores `corpora/` from it and verifies each hash. The source bytes and the built packs are git-ignored; the manifest is committed, so the corpus rebuilds from it.
