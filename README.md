![SageRAG. RAG done right. Build packs from your books and documents. The context you need for humans or LLMs.](assets/banner.png)

# SageRAG

SageRAG builds a searchable pack from your documents and returns passages from it, at the command line or through a tool-using model. A pack is text. A question returns the passages that match it, each marked with its source file, page, and section, set into a template. The template says what the passages are for: fact to rely on, a voice to write in, or a comment beside the work.

Building a pack reads each document with Docling, splits the text into chunks, and stores them in a SQLite database as vectors from a local Qwen3 model, alongside a keyword index. A query searches that database by meaning and by keyword at once, and a cross-encoder reorders the results so the closest come first.

## Requirements

- A Homebrew Python, version 3.11 or later. The macOS and python.org builds cannot load the SQLite extension a pack uses.
- Room for PyTorch, which the install pulls, and for the embedding model (Qwen3-Embedding-0.6B, 1.2 GB) and the reranker (bge-reranker-v2-m3, 2.3 GB). The first run downloads them. Both run on your computer.

## Install

```
git clone https://github.com/laffeyp/sagerag
cd sagerag
python3.12 -m venv .venv
.venv/bin/pip install .
```

Run SageRAG from the `sagerag` directory, where it keeps your packs.

Compression (the `--compress` flag) needs two more installs:

```
.venv/bin/pip install '.[compress]'
.venv/bin/python -m spacy download xx_sent_ud_sm
```

## Use

Point SageRAG at a folder of documents — one file or a thousand, in PDF, EPUB, DOCX, HTML, or plain text — and name the pack:

```
.venv/bin/sagerag add ~/docs --name mydocs --profile technical
```

`--profile` matches the chunk size to the text: `prose` for essays and books, `technical` for manuals and papers, `code` for source files. `--for "a note"` records what the pack is for; `packs` shows it, and a model connected to the server sees it.

Before building, check the books. It takes seconds and says which need care, such as a scan or a PDF with no bookmarks. Scans are read by text recognition, on a Mac by Apple's own:

```
.venv/bin/sagerag check ~/docs
```

Build the pack, then ask it questions:

```
.venv/bin/sagerag build mydocs
.venv/bin/sagerag query mydocs "your question"
```

`build` reads, chunks, and embeds every document. It saves each one as it finishes, so a build that is stopped goes on from there. Contents pages and back indexes are kept out of the search. Add the pack with `--captions` to have a vision model describe its figures as well; that needs Ollama and is slow. `query` prints the passages that answer the question, each with its citation. `sagerag --help` lists every command with its options; `--top`, `--sentences`, `--compress` and `--template` work the same on `query`, `repl` and `serve`.

To say what the passages are for, write a template: a text file with `{{passages}}` where they go, and `{{pack}}` for the pack's name if you want it.

```
Write in the voice of these passages. Do not use them as fact; do not copy their wording.

{{passages}}
```

Pass it to `query`, `repl`, or `serve`:

```
.venv/bin/sagerag query mydocs "a man comes home to an empty house" --template voice.txt
```

Without `--template`, the passages come under a plain heading, "Commentary", with the pack's name.

Every passage is cited by document and page. To read the page it came from:

```
.venv/bin/sagerag open mydocs "Some Book.pdf" 42
```

A text file has no pages, so it is kept in numbered parts of about a page each, and cited by part.

`.venv/bin/sagerag packs` lists your packs, and `.venv/bin/sagerag remove mydocs old.pdf` takes a document out of the pack, after asking; the file itself is kept. Nothing else takes one out: if a file goes missing from the folder, the pack keeps what it read. When a pack is rebuilt with other settings, the one before it stays beside it as `pack.previous.db`.

To keep querying by hand, run the loop:

```
.venv/bin/sagerag repl
```

Type a question and read the passages that come back. `:open <n>` opens the page that passage n came from, and `:next` and `:back` turn the page. `:<pack>` switches to that pack, `:top <k>` sets how many passages, `:sentences <n>` caps each passage to its n most relevant sentences (2 for a couple, about 6 for a paragraph), `:compress <score>` drops sentences scoring below that (0 to 1; higher keeps fewer), `:packs` lists them, `:q` quits. The models load once, so each query after the first is quick.

At a terminal, long results open in your pager: space for the next page, `q` to go back. `--no-pager` turns that off. In a pipe or a file, `query` and `packs` print plain text.

## Let an AI assistant search your packs

```
.venv/bin/sagerag serve --dir .
```

This runs an MCP server that any MCP client can use. The model is told which packs you have and what is in them, and gets two tools:

- `retrieve(query, packs, top, sentences)` returns one part per pack: its passages, set into the template. With `sentences` at 2 it is a short list of places to look.
- `open_page(pack, document, page)` returns one whole page, so the model can read on from a citation. It may open 5 pages for each question; `serve --pages <n>` changes that, and `--pages 0` turns it off.

Each pack is also offered as a prompt and a resource. Choosing a pack's prompt makes it the one searched when none is named; its resource lists its documents. `--template FILE` works here too.

To use it from Claude Code, register the server once, then restart the session:

```
claude mcp add sagerag -- /path/to/sagerag/.venv/bin/sagerag serve --dir /path/to/sagerag
```

The model then looks things up in your packs.

To trim each passage, pass `--compress FLOOR` (0 to 1) to `query` or `serve`. It scores every sentence of a passage against the question with a trained reranker and keeps the ones scoring above FLOOR. It uses the compression extra from Install.

## License

PolyForm Noncommercial 1.0.0; see `LICENSE`.
