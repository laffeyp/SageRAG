# SageRAG

SageRAG builds a searchable pack from your documents and returns passages from it, at the command line or through a tool-using model. A pack is used one of two ways. A knowledge pack returns the passages that match a question, each marked with its source file, page, and section, to use as fact. A style pack returns a sample of its writing, for a model to imitate.

Building a pack reads each document with Docling, splits the text into chunks, and stores them in a SQLite database as vectors from a local Qwen3 model, alongside a keyword index. A query searches that database by meaning and by keyword at once, and a cross-encoder reorders the results so the closest come first.

## Requirements

- A Homebrew Python, version 3.11 or later. The macOS and python.org builds cannot load the SQLite extension a pack uses.
- Room for PyTorch and the embedding and reranker models. The install pulls PyTorch; the first run downloads the models.

## Install

```
git clone https://github.com/laffeyp/sagerag
cd sagerag
python3.12 -m venv .venv
.venv/bin/pip install .
```

Run SageRAG from the `sagerag` directory, where it keeps your packs.

Knowledge compression (the `--compress` flag) needs two more installs:

```
.venv/bin/pip install '.[compress]'
.venv/bin/python -m spacy download xx_sent_ud_sm
```

## Use

Point SageRAG at a folder of documents — one file or a thousand, in PDF, EPUB, DOCX, HTML, or plain text — and name the pack:

```
.venv/bin/sagerag add knowledge ~/docs --name mydocs --profile technical
```

`--profile` matches the chunk size to the text: `prose` for essays and books, `technical` for manuals and papers, `code` for source files.

Build the pack, then ask it questions:

```
.venv/bin/sagerag build mydocs
.venv/bin/sagerag query mydocs "your question"
```

`build` reads, chunks, and embeds every document; with Ollama running it also captions the figures in PDFs. `query` prints the passages that answer the question, each with its citation.

Build a style pack the same way, from prose whose voice you want:

```
.venv/bin/sagerag add style ~/essays --name myvoice --description "short, plain, active voice"
.venv/bin/sagerag build myvoice
```

A style pack returns a sample of its passages and the description, for a model to imitate.

`.venv/bin/sagerag packs` lists your packs, and `.venv/bin/sagerag remove mydocs old.pdf` drops a document.

To keep querying by hand, run the loop:

```
.venv/bin/sagerag repl
```

Type a question and read the passages that come back. A colon and a pack's name switches to that pack (`:books`), `:top N` sets how many passages, `:sentences N` caps each passage to its N most relevant sentences (2 for a couple, about 6 for a paragraph), `:compress FLOOR` trims by a relevance floor (0 to 1; higher keeps fewer), `:packs` lists them, `:q` quits. The models load once, so each query after the first is quick.

## Serve to a model

```
.venv/bin/sagerag serve --dir .
```

This runs an MCP server with one tool, `retrieve(query, packs)`, which returns one part per pack: a knowledge part to ground an answer and a style part of examples to imitate. Any MCP client can call it.

To use it from Claude Code, register the server once, then restart the session:

```
claude mcp add sagerag -- /path/to/sagerag/.venv/bin/sagerag serve --dir /path/to/sagerag
```

The model then calls `retrieve` against your packs by name.

To trim each knowledge passage, pass `--compress FLOOR` (0 to 1) to `query` or `serve`. It scores every sentence of a passage against the question with a trained reranker and keeps the ones scoring above FLOOR. It uses the compression extra from Install.

## License

PolyForm Noncommercial 1.0.0; see `LICENSE`.
