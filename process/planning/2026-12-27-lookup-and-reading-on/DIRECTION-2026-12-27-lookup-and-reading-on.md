# Lookup, and reading on from it

*2026-12-27. Built 2026-12-28 by sprints 037–045; the design is `DESIGN-2026-12-27-lookup.md` in this folder. What follows is the direction as it stood before the work. The first version of this document, with its sources and measurements, is in git at `db1f1d1`.*

## The idea

A pack works like the index of a book, across a whole shelf. Ask a question in plain words and get a short list: a sentence or two from each place, with the book and the page. Then open the page that looks right.

This is where the name comes from. The sage is the commentator, as in the *I Ching* and other old books read with their commentaries: a line or two set beside the matter at hand.

It is not only a way to feed a prompt. It is a way to look things up in the source itself.

## How it works

1. Ask, and get the short list.
2. Open one page.
3. Take what is needed, and go back to the list.

A person can do this now: the list gives the page, and they open the PDF. A model cannot open the book, so the server has to hand it the page.

**The server limits how many pages a model may open for one question.** That limit is what keeps it out of a rabbit hole and keeps its context from filling. This is a judgment; no model has tried it yet.

## Options

| Option | State |
|---|---|
| How many places in the list | built: `--top` |
| How many sentences from each | built: `--sentences` |
| Tell a model which packs exist | not built; needed first, see `BLACKBOARD.md`, 2026-12-27 |
| Open a page | not built |
| Limit on pages opened per question | not built; the number is not chosen |
| Turn opening on or off for a model | not built |

## Better packs

The short list is only as good as the pack behind it. The five packs on disk are ad hoc test packs, made from the books at hand to get the tool working. Asked to "only go and get the rest of the data when somebody actually asks for it", `sw-arch` had the right passage, Lazy Load, and ranked it fourth. Two changes to how a pack is built, then a rebuild:

**1. Index each passage with its full title path.** Common practice, and missed here. Search and reranking read only the passage's text. The book and section are stored, but only printed in the citation. The path goes at the top of the text before it is indexed:

> Patterns of Enterprise Application Architecture > Lazy Load
> An object that doesn't contain all of the data you need but knows how to get it...

The pack stores only the nearest heading. The next passage in that chapter is labeled "How It Works", with nothing to say it is about Lazy Load. It needs the whole path: book, pattern, "How It Works".

**2. Leave out what is not the book.** A step before indexing, half built. The build drops contents pages stored as plain text (`is_toc_like`, `sagerag/build.py`). It still has to drop:

- contents pages stored as tables, such as Release It! p. 6, which a rebuild today would bring back;
- the index at the back of a book;
- captions written by the vision model, 1,564 of the 6,244 passages in `sw-arch`.

## To settle

- **What opening returns:** the page, the section, or the text around the passage. The page is the simplest. Plain-text files have no pages, so they need the text around the passage.
- **Where the page comes from:** the pack, or the PDF itself. A pack stores overlapping chunks, not whole pages.
- **What counts as one question,** so the server knows when to start the count again.

## Known

- Eight places at two sentences each cost about 640 tokens; the eight full passages returned by default cost about 3,400. A page is about 520. Measured on five questions to `sw-arch`.
- The search score does not show which place is the right one. Whoever asks has to read the sentences and choose.
