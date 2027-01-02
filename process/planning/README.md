# Planning index

One row per piece of work. A new piece of work gets a folder and a row the day
its first document is written; its status changes when its closing document is
written. The task cards are in `../tasks/`; the decision log is `../../BLACKBOARD.md`.

| Folder | Piece of work | Status | Tasks |
|---|---|---|---|
| `2026-12-04-founding-spec/` | The founding specification; round 2 supersedes round 1 (in `superseded/`) | superseded in part — ingestion and retrieval stand; the knowledge/style split was removed by the 2026-12-11 reshape | sprints 001–014 |
| `2026-12-09-productionization/` | Productionization: durable packs, honest evaluation, real-backend tests, the served pipeline, packaging, the CLI, and the README | closed — acceptance pass 13/13 (sprint 030) | sprints 015–030 |
| `2026-12-10-style-and-direct-query/` | The transform between retrieval and use: per-kind presentation, routed results, the style pack un-shelved, and querying a pack directly | closed — built 2026-12-10/11; routed parts and direct query stand, the style pack was removed by the 2026-12-11 reshape | — |
| `2026-12-11-rag-usage-and-fidelity/` | Findings from interactive use: pull vs nudge usage, how much of a pack is the book versus model-written captions (measured), honest block framing, and the directions that follow | active — findings collated, directions open | — |
| `2026-12-11-sagerag-reshape/` | A pack is text, retrieval is one path, presentation is a template with a commentary default; drops the knowledge/style type. The shape that matches the SageRAG name | closed — built 2026-12-27; test packs not built, no sprint needed them | sprints 031–035 |
| `2026-12-27-lookup-and-reading-on/` | Next direction: a pack used like a book index. Ask, get a sentence or two and a page from each place, open a page; the server limits how many pages a model may open. Also what a better pack needs: title paths in the index, and only the book's own text | closed — built 2026-12-28 | sprints 037–045 |
| `2026-12-28-docling-ingestion/` | Ingestion uses Docling's own heading levels, chunker and labels; ours stay behind a setting; a check before a book goes in | closed — built 2026-12-28, two faults fixed 2026-12-29 | sprints 046–052 |
| `2026-12-30-big-packs/` | A build that can take hundreds of books: each saved when it is done, resumed after a stop, bounded in memory | closed — built 2026-12-30 | sprints 053–055 |
| `2026-12-30-restructure/` | The package divided by what each part does: ingestion, packs, indexing, retrieval, inference, cli, server. Four passes, behavior unchanged | closed — built 2026-12-31 | sprints 060–070; the signatures of pass 3 are in `SKELETON-2026-12-31-pass-3.md` |
| `2027-01-01-core-against-best-practice/` | Every choice in cutting and searching, against its source: what to keep, change or remove | closed — built 2027-01-02 | sprints 074–077; what was tested is in `../reports/` |
