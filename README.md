# StyleRAG

StyleRAG turns a folder of documents into a searchable pack and serves it to a tool-using model over MCP. A pack is one of two kinds: a knowledge pack returns cited passages — source file, page, and section — to answer from; a style pack returns example passages to imitate.

It reads PDF, EPUB, DOCX, HTML, and plain text. Tables and figure captions become their own passages. A pack is a SQLite database — dense vectors and a keyword index — with a small manifest; retrieval runs dense and keyword search together and reranks the result with a cross-encoder.

A style pack is built from example prose. It returns a sample of its passages and a written description of the voice, the same for every query, and a model writes in that voice instead of quoting it.

## Requirements

- Python 3.11 or later from Homebrew. The stock macOS and python.org builds cannot load the `sqlite-vec` extension.
- The embedder and reranker run in process through `sentence-transformers`, which pulls torch.
- Ollama, only to caption figures in PDFs.

## Install

Requires a Homebrew Python 3.11 or later (see Requirements); the stock macOS and python.org builds cannot load `sqlite-vec`.

```
python3.12 -m venv .venv
.venv/bin/pip install .
```

The `stylerag` command operates on the directory it runs in.

## Use

```
stylerag add knowledge path/to/docs --name mydocs --profile technical
stylerag add style path/to/prose --name myvoice --description "short, plain, active voice"
stylerag build mydocs
stylerag packs
stylerag query mydocs "your question"
stylerag remove mydocs old.pdf
stylerag serve
```

`stylerag query` retrieves and prints the cited passages; it does not generate. With no question it reads questions from stdin until a blank line.

`--profile` sets the chunk size for the kind of text: `prose`, `technical`, or `code`.

`stylerag serve` runs an MCP server over stdio with one tool, `retrieve(query, packs)`. It returns one part per pack: a `KNOWLEDGE_CONTEXT` part to ground an answer, a `STYLE_CONTEXT` part to set the voice. Point an MCP client at the command.

`--compress FLOOR` (0 to 1) on `query` or `serve` prunes each knowledge chunk to the sentences that support the answer, using Provence's trained head (`naver/xprovence-reranker-bgem3-v2`). Off by default. It needs the extra: `pip install 'stylerag[compress]'`, then `python -m spacy download xx_sent_ud_sm`. The model runs its own code on load (`trust_remote_code`).

## Repository

`RUNBOOK-2026-12-10-project-r1.md` builds, tests, serves, and recovers the project.

| Path | What it is |
| --- | --- |
| `stylerag/` | the package: CLI, build pipeline, retrieval, the MCP server, and the swappable extractor, embedder, reranker, and captioner adapters |
| `signals/` | the locked signal vocabulary the code emits against |
| `tests/` | the test suite; `-m through_real` runs the real backends |
| `eval/` | the held-out question set and the scoring and acceptance scripts |
| `process/` | planning documents and task cards |
| `corpus.json` | the document manifest `stylerag fetch` restores `corpora/` from |

## License

PolyForm Noncommercial 1.0.0; see `LICENSE`.
