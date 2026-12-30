# Design: packs of hundreds of books

*2026-12-30. Sprints 053–055.*

## What grows with a pack

Read from the code, with rates measured on the packs that exist. A pack of 500 books at the rate of `sw-arch` is about 220,000 passages.

| Step | How it grows | At 500 books | Verdict |
|---|---|---|---|
| Vector search | with the passages: 3.6 ms for 4,485 | about 0.2 s | leave |
| Keyword search | with the matches: 0.8 ms for 4,485 | about 0.04 s | leave |
| Reranking | fixed: 30 passages | the same | leave |
| Memory during a build | every book, picture and vector is held to the end | tens of gigabytes | fix |
| Work lost in a crash | all of it | all of it | fix |
| Workers | one for each book, up to the processor count; 7 GB for a short book, 25 GB for 1,313 pages | more than the machine has | fix |
| Cutting a book into pages | with the square of its length: the whole book is walked for each page, 48–74 s for 400 pages | minutes for a long book | fix |
| Listing a pack's documents | documents times passages: no index on `chunks.source_id` | seconds, on each listing | fix |

Whether the right passage is still found among 220,000 is not a matter of cost and cannot be read from the code. The 176 questions of `sw-arch` asked of a pack eight times its size measure the first step of it.

## The changes

- **Each book is saved when it is done.** One transaction for each: its rows, vectors and keyword entries together. Books are handled in the order they finish.
- **A build goes on from where it stopped.** A new pack is written to `pack.building.db` beside the old one and takes its place at the end, so the old pack can be searched until then. The unfinished file records what it was built with; the next build with the same settings goes on from it, and with others starts again.
- **The keyword index is kept up to date book by book.** FTS5's own statements for an external-content table do this (sqlite.org/fts5.html, 4.4.3). A full rebuild after each book would grow with the square of the pack.
- **One worker for each 24 GB of memory,** and never more than the processors or the books: 5 on a 128 GB machine. More is not faster. Twelve workers held 150 GB, swapped, and read seven mostly short books in eight minutes; three read 1,011 pages in 45 seconds. They share one graphics processor.
- **Pictures are cut from their own pages.** Docling's `generate_picture_images` holds an image of every page until the end of the book. Without it a 1,313-page book peaks at 17 GB and not 25.
- **Workers end with the build,** whether it is stopped with Ctrl-C or killed.
- **A book that kills its worker is skipped, not the build.** The books in hand when a worker dies are tried again one at a time, and the one that dies alone is reported as `extractor_error`.
- **A book is walked once for its pages.** 0.3 s for 400 pages; the same text on 314 of 315 pages compared, and 48 more words of the book on the other.
- **An index on `chunks.source_id`.**

Vocabulary 0.7 covers this; no new tag. A book already in an unfinished pack is `SOURCE_UNCHANGED`.

## Sprints

| # | Sprint | Files |
|---|---|---|
| 053 | Save each book; go on after a stop | `build.py`, `schema.py`, `display.py` |
| 054 | One walk for the pages | `extraction.py` |
| 055 | Confirm on 83 books | results on the card |
