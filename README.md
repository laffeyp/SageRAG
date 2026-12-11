# StyleRAG

StyleRAG builds a searchable pack from a folder of documents and either answers from it at the command line or serves it to a tool-using model over MCP. A pack is one of two kinds: a knowledge pack returns cited passages — with the source file, page, and section — to answer from; a style pack returns example passages to write in the voice of.

Docling extracts the text, tables, and figure captions from each document; the text is chunked and embedded with Qwen3; a pack is a SQLite database holding the chunks, their vectors, and a keyword index. A query runs dense and keyword search together and reranks the result with a cross-encoder.

## Requirements

- macOS with a Homebrew Python, version 3.11 or later. The stock macOS and python.org builds cannot load the `sqlite-vec` extension a pack uses.
- The embedder and reranker download on first use and run in process through `sentence-transformers`, which installs PyTorch.
- Ollama is optional, used only to caption figures inside PDFs.

## Install

```
git clone https://github.com/laffeyp/stylerag
cd stylerag
python3.12 -m venv .venv
.venv/bin/pip install .
```

Run every command below from the `stylerag` directory; the tool reads and writes its registry and packs there.

## Use

Build a knowledge pack from a folder of documents, then query it:

```
.venv/bin/stylerag add knowledge ~/docs --name mydocs --profile technical
.venv/bin/stylerag build mydocs
.venv/bin/stylerag query mydocs "your question"
```

`--profile` is `prose`, `technical`, or `code`, which sets the chunk size. `query` prints the retrieved passages with their citations; it does not generate. `.venv/bin/stylerag packs` lists built packs; `.venv/bin/stylerag remove mydocs old.pdf` drops one document.

Build a style pack the same way, from prose whose voice you want:

```
.venv/bin/stylerag add style ~/essays --name myvoice --description "short, plain, active voice"
.venv/bin/stylerag build myvoice
```

A style pack returns a sample of its passages and the written description, the same for every query, for a model to write in that voice.

Serve a pack to a tool-using model over MCP:

```
.venv/bin/stylerag serve
```

This runs an MCP server on stdio with one tool, `retrieve(query, packs)`, which returns one part per pack: a `KNOWLEDGE_CONTEXT` part to ground an answer and a `STYLE_CONTEXT` part to set the voice. Add the command to an MCP client's server list.

To prune each knowledge chunk to the sentences that support the answer, pass `--compress FLOOR` (0 to 1) to `query` or `serve`. It needs an extra:

```
.venv/bin/pip install '.[compress]'
.venv/bin/python -m spacy download xx_sent_ud_sm
```

## License

PolyForm Noncommercial 1.0.0; see `LICENSE`.
