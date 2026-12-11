# StyleRAG

StyleRAG turns a folder of documents into a searchable pack and serves it to a tool-using model over MCP. A pack is built as one of two kinds: a **knowledge pack** returns cited passages to answer from, a **style pack** returns a voice to write in. Add documents, build the pack, run the server; a connected model retrieves from the library and gets back either grounding fact — with the source file, page, and section cited — or a voice to match.

It reads PDF, EPUB, DOCX, HTML, and plain text. Tables and figure captions are kept as their own passages. A pack is a SQLite database — dense vectors plus a keyword index — and a small manifest; retrieval runs dense and keyword search together and reranks the result with a cross-encoder.

A style pack holds prose whose voice is the point — a writer's essays, or a house style. It does not answer the question; it returns a representative sample of those passages plus a short written description of the voice, the same whatever the query, for a model to write in that voice rather than quote it.

## Requirements

- Python 3.11 or later from Homebrew. The stock macOS and python.org builds cannot load the `sqlite-vec` extension.
- The embedder and reranker run in process through `sentence-transformers`, which pulls torch.
- Ollama, only if you want figures in PDFs captioned.

## Install

```
python -m venv .venv
.venv/bin/pip install .
```

This installs the `stylerag` command. It operates on the directory you run it in.

## Use

```
stylerag add knowledge path/to/docs --name mydocs --profile technical
stylerag build mydocs
stylerag packs
stylerag remove mydocs old.pdf
stylerag query mydocs "your question"
stylerag serve
```

`stylerag query` talks to a pack directly: it retrieves and prints the cited passages, no model in the loop. With no question it opens a read loop over the pack.

`--profile` sets the chunk size for the kind of text: `prose`, `technical`, or `code`.

`stylerag serve` runs an MCP server over stdio with one tool, `retrieve(query, packs)`. It returns one labeled part per pack — a `KNOWLEDGE_CONTEXT` part to use as grounding fact, a `STYLE_CONTEXT` part to use as a voice instruction — so a client places each where it belongs rather than pasting one blob. Point an MCP client at that command.

Knowledge retrieval can prune each returned chunk to the sentences that support the answer — Provence's trained keep/drop head (`naver/xprovence-reranker-bgem3-v2`), via `stylerag query --compress FLOOR` or `stylerag serve --compress FLOOR` (0 to 1; 0.3 conservative, 0.7 aggressive). Off by default. It needs the `compress` extra: `pip install 'stylerag[compress]'`, then `python -m spacy download xx_sent_ud_sm`; the model downloads on first use and runs its own code (`trust_remote_code`). The model is CC BY-NC-ND, which fits StyleRAG's noncommercial license.

## Any folder, two views

A pack's type is how you build it, not what the texts are. Build a folder as `knowledge` to pull cited fact, as `style` to pull the voice, or both — the same documents under `name.knowledge` and `name.style`.

## Three ways to use a pack

- **Context hook.** A host sends the user's input to StyleRAG and passes the returned passages to the model with it — retrieval every turn, automatic. Traditional RAG.
- **Retrieval tool.** The model calls `retrieve` when it decides it needs context. This is what `stylerag serve` exposes over MCP.
- **Direct query.** `stylerag query` returns the cited passages to a person, or to a model given it as a tool — no generation in the loop.

## Repository

`RUNBOOK-2026-12-10-project-r1.md` at the root builds, tests, serves, and recovers the project.

| Path | What it is |
| --- | --- |
| `stylerag/` | the package: CLI, build pipeline, retrieval, the MCP server, and the swappable extractor, embedder, reranker, and captioner adapters |
| `signals/` | the locked signal vocabulary the code emits against |
| `tests/` | the test suite; `-m through_real` runs the real backends |
| `eval/` | the held-out question set and the scoring, sweep, and acceptance scripts |
| `process/` | planning documents and the task cards (the sprints) |
| `corpus.json` | the document manifest `stylerag fetch` restores `corpora/` from |

## License

PolyForm Noncommercial 1.0.0; see `LICENSE`.

