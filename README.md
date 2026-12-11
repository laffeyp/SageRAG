# StyleRAG

StyleRAG builds a searchable pack from your documents and answers questions from it, at the command line or through a tool-using model. It does two jobs. A knowledge pack returns the passages that answer a question, each marked with its source file, page, and section. A style pack returns passages that carry a voice, for a model to write in.

Building a pack reads each document with Docling, splits the text into chunks, and stores them in a SQLite database as vectors from a local Qwen3 model, alongside a keyword index. A query searches that database by meaning and by keyword at once, and a cross-encoder reorders the results so the closest come first.

## Requirements

- A Homebrew Python, version 3.11 or later. The macOS and python.org builds cannot load the SQLite extension a pack uses.
- Room for PyTorch and the embedding and reranker models. The install pulls PyTorch; the first run downloads the models.

## Install

```
git clone https://github.com/laffeyp/stylerag
cd stylerag
python3.12 -m venv .venv
.venv/bin/pip install .
```

Run StyleRAG from the `stylerag` directory, where it keeps your packs.

## Use

Point StyleRAG at a folder of documents — one file or a thousand, in PDF, EPUB, DOCX, HTML, or plain text — and name the pack:

```
.venv/bin/stylerag add knowledge ~/docs --name mydocs --profile technical
```

`--profile` matches the chunk size to the text: `prose` for essays and books, `technical` for manuals and papers, `code` for source files.

Build the pack, then ask it questions:

```
.venv/bin/stylerag build mydocs
.venv/bin/stylerag query mydocs "your question"
```

`build` reads, chunks, and embeds every document; with Ollama running it also captions the figures in PDFs. `query` prints the passages that answer the question, each with its citation.

Build a style pack the same way, from prose whose voice you want:

```
.venv/bin/stylerag add style ~/essays --name myvoice --description "short, plain, active voice"
.venv/bin/stylerag build myvoice
```

A style pack returns a sample of its passages and the description, for a model to write in that voice.

`.venv/bin/stylerag packs` lists your packs, and `.venv/bin/stylerag remove mydocs old.pdf` drops a document.

To keep querying by hand, run the loop:

```
.venv/bin/stylerag repl
```

Type a question and read the passages that come back. `:name` switches to another pack, `:packs` lists them, `:q` quits. The models load once, so each query after the first is quick.

## Serve to a model

```
.venv/bin/stylerag serve --dir .
```

This runs an MCP server with one tool, `retrieve(query, packs)`, which returns one part per pack: a knowledge part to ground an answer and a style part to set the voice. Any MCP client can call it.

To use it from Claude Code, register the server once, then restart the session:

```
claude mcp add stylerag -- /path/to/stylerag/.venv/bin/stylerag serve --dir /path/to/stylerag
```

The model then calls `retrieve` against your packs by name.

To shorten each knowledge passage to the sentences that answer the question, pass `--compress 0.3` to `query` or `serve`. It needs one more install:

```
.venv/bin/pip install '.[compress]'
.venv/bin/python -m spacy download xx_sent_ud_sm
```

## License

PolyForm Noncommercial 1.0.0; see `LICENSE`.
