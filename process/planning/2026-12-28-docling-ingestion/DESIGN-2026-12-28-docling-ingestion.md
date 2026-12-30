# Design: let Docling do the ingestion

*2026-12-28, amended 2026-12-29. Sprints 046–052.*

## The fault

Docling returns a structured book: headings, tables, code, contents pages, page numbers, each item labeled. `sagerag/extraction.py` turned that into one string of Markdown at the start, and everything after guessed the structure back. The symptom that showed it: the Proxy pattern of Design Patterns was labeled Flyweight, because Docling had read the title "PROXY" on page 227, filed it as a running page header, and the title guesser never saw it.

## The rule

Use what Docling has. Write our own only for what it does not do. Our earlier version stays, behind a setting.

| Need | From Docling |
|---|---|
| Heading levels | `heading_hierarchy_options.enabled` (bookmarks, then numbering, then font) |
| Splitting, title paths, token counting | `HybridChunker`, with the embedding model's own tokenizer |
| Contents pages and back indexes | the `document_index` label |
| Whole pages | `export_to_markdown(page_no=...)` |
| Words inside pictures | `traverse_pictures`, off by default |

**Ours, because Docling does not do it:**

- **A title filed as a page header.** Docling's heading step promotes a list item that a bookmark names. It does not look at page headers. Ours does the same for them, by the same matching, before Docling's step runs. It goes in through Docling's own opening for this, a pipeline class with a different heading model. Grounds: over the 1,619 bookmarks in `corpora/`, 99% have their title on the page they point to.
- **An index a bookmark names** and Docling did not label.
- **Headings the bookmarks do not name go under the last one they do.** Docling ranks the two kinds on separate scales. Found in sprint 046 on whole books: "Figure 9.12." stood over "Chapter Ten". Grounds: the bookmarks are the document's own tree (ISO 32000-1, 12.3.3).
- **A heading inside a picture is words, not a section.** Needed once the words in pictures are read.

## The setting

`sagerag add --structure docling|own`, `docling` by default. `own` is the version of sprints 038–041. The choice is kept in the registry and in `pack.json`; changing it rebuilds the pack. Text and Markdown files do not go through Docling and are the same either way.

## Checking a book first

`sagerag check <folder|file>` reads each PDF in seconds, without Docling, and says what a person should look at before a build: whether it has text or needs OCR; whether it has bookmarks, and how deep; bookmarks whose title is not on their page; and which pages the bookmarks call contents or index.

## Sprints

| # | Sprint | Files |
|---|---|---|
| 046 | Extraction keeps Docling's document and its passages | `extraction.py`, `docling_headings.py` |
| 047 | The build uses them; the setting | `build.py`, `cli.py` |
| 048 | `sagerag check` | `checking.py`, `cli.py`, `display.py` |
| 049 | Rebuild and compare | `eval/` results |
| 050 | Only the book's words: no picture labels | `extraction.py`, `build.py` |
| 051 | Short sections are joined to a neighbor | `extraction.py` |
| 052 | Rebuild and compare | `eval/` results |

No new signal tag is needed.

## Two faults found on 2026-12-29

**Picture labels stored as text.** Docling labels each picture by type ("Flow chart", "Logo"), which the build needs to skip logos. Its Markdown writer also prints the label into the text, by default. The labels were in about 32% of the passages of `sw-arch`, 24% of `git` and 15% of `books`, and in the stored pages. Docling's own setting turns this off: `include_picture_classification=False`. It applies to the passages, the pages, and `--structure own`.

**Passages too short to be worth returning.** `HybridChunker` joins neighbors only when their headings are the same, so a one-line section ("Also Known As: Policy") always stands alone. Under 25 tokens: 6% of the passages of `sw-arch` and `books`, 2% of `git`; they took 10% of the first five places in vector search over the `sw-arch` questions. Docling has no setting for this, so the joining is ours, after its chunker:

- A passage under 25 tokens is joined to the passage before or after it when the two belong together: they share a parent heading, or one is the text of the other's parent section.
- The joined passage falls under the heading the two share. Each part keeps its own heading, in the text.
- It must fit in one passage. Where both neighbors fit, the smaller is taken.
- A passage with no such neighbor is left as it is.

A pack built before this is rebuilt at the next `sagerag build` (schema 4).
