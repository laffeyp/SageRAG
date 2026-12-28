# Design: lookup, better packs, and the MCP surface

*2026-12-27. Builds the direction in this folder and the open proposals in `signals/proposals.json`. Sprints 037–045.*

## Better packs

**The full title path.** A PDF's own outline gives book, part, chapter and section with page numbers; 13 of the 14 PDFs here have one. Docling gives nearly every heading the same level, so headings alone cannot. The path of a passage is: book, then the outline entries it falls under, then its own heading. A heading whose words recur through a book ("How It Works", "Motivation") is a subheading of the last heading that does not recur; that covers a book with no outline. The path is indexed with the text for meaning and for keywords, is read by the reranker, and is shown in the citation.

**Only the book's text.** Dropped before indexing: contents pages, stored as text or as tables, and the back index. Captions written by the vision model are off unless a pack is added with `--captions`; the figures and the book's own captions stay.

**Whole pages.** The pack stores the text of each page. A source without pages is stored in numbered parts of about a page each, and its citations name the part.

A pack built before this keeps working and is rebuilt whole the next time it is built (schema 3).

## Lookup

- **Ask.** `retrieve(query, packs, top, sentences)`. `sentences=2` gives the short list.
- **Open.** `open_page(pack, document, page)` returns that page. The citation is the reference; there is no other id to keep.
- **Limit.** `serve --pages <n>`: a model may open n pages for each question it asks, 5 unless set. A new `retrieve` starts the count again. `--pages 0` turns opening off, and the tool is not listed.

Five pages at about 520 tokens are 2,600, less than one plain retrieve of eight full passages (3,444).

A person has the same: `sagerag open <pack> <document> <page>`, and in the REPL `:open <n>`, `:next`, `:back`.

## Telling a model which packs exist

The tool's description lists every built pack: its name, its label if it has one, and its documents. Every MCP client shows a model the tool descriptions; not every client shows it resources. A call that names no pack, or a wrong one, is answered with the names that exist.

## MCP prompts and resources

- **Resources:** one per pack, `sagerag://pack/<name>`, giving its label, documents and page counts. Pages are not resources, because that would go round the limit.
- **Prompts:** one per pack. Choosing one makes the pack active for the session, and `retrieve` without `packs` then searches the active packs.

## Sprints

| # | Sprint | Files |
|---|---|---|
| 037 | Vocabulary v0.7 | `signals/0.7.json`, rationale, `signals.py`, `build.py` |
| 038 | Extraction returns whole pages and the outline | `extraction.py` |
| 039 | Title paths | `titles.py` |
| 040 | Only the book's text | `titles.py`, `build.py`, `cli.py` |
| 041 | The pack stores pages and indexes titles | `schema.py`, `build.py`, `retrieval.py` |
| 042 | Open a page, for a person | `reading.py`, `cli.py`, `display.py` |
| 043 | MCP: the packs named, and `open_page` with its limit | `server.py`, `cli.py` |
| 044 | MCP prompts, resources, active packs | `server.py` |
| 045 | Rebuild the five packs and measure | none; `eval/` results |
