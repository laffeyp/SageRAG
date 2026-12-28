# Lookup, and reading on from it

*2026-12-27. A direction, recorded so it is not lost. Nothing here is built, scheduled, or decided. It carries on from sections 7 and 8 of `process/planning/2026-12-11-rag-usage-and-fidelity/`, which name commentary and targeted lookup.*

## Where the name comes from

The sage in SageRAG is the commentator. Old books carry a commentary tradition: the *I Ching* is read with its commentaries, and other old books set a line or two from a teacher beside the text. A pack at one or two sentences a passage does the same. It sets a few of the books' own words beside the matter at hand.

## The use that turned up

Set the REPL to two sentences and three or four passages, and ask a plain question: "best way to do caching". What comes back is not context for a prompt. It is an answer to "where do my books talk about this": the best couple of sentences from each place, with the book and the page.

This works today. `sagerag query sw-arch "best way to do caching" --top 4 --sentences 2`, run 2026-12-27, gave:

| Book | Page | Section |
|---|---|---|
| Building Microservices | 83 | Caching |
| Building Microservices | 84 | Client-Side, Proxy, and Server-Side Caching |
| Release It! | 208 | 10.2 Use Caching Carefully |
| Release It! | 212 | The Profanity Master |

So retrieval is not only for putting context into a model's prompt. It is also a way to query knowledge: short quotations first, each with a reference to go and read.

## What is missing: reading on

The short answer needs a second step that opens it up: "give me that page", "give me those pages", "expand on that one". A person and a model need it in different forms.

- **A person** has the PDF. They open it at page 83 and read. The reference is enough, though a command that shows the page would save the trip.
- **A model** cannot open the book. The reference is a dead end unless the server also gives it a way to follow one: ask for that page, or that run of pages, and get the text.

With both steps a model could look something up in a few sentences, choose which places are worth reading, and read only those. On the server this should be something the user can turn on and off.

## Two different acts: confirming and finding

A model asked to research something tends to search for what it already remembers: an author, a year, the exact term. The query contains the answer, so the search can only confirm it. That happened while this document was being written. Six web searches in a row named the papers they were meant to find.

Finding is the other act. The question describes the problem in plain words, by someone who does not know what the answer is called. Two things then differ from web search as a model usually gets it:

- What comes back is the book's own sentences and a page, not another model's summary of a page. The web search tool used here returned a summary each time.
- The books can answer with something the asker did not know to name. Asked how to "only go and get the rest of the data when somebody actually asks for it", the packs returned Lazy Load (Patterns of Enterprise Application Architecture, p. 200) and the image proxy (Design Patterns, p. 227). Both are the pattern the question describes, and the question names neither.

The books may also not hold the answer, and today nothing says so reliably. The reranker's score does not: Lazy Load, the right answer, scored 0.08, fourth in its list, while a passage on how small a service should be scored 0.70 on a question about handing over large data. Whoever asks has to read the leads and judge. A stopping rule cannot rest on the score.

So the lookup should push the asker, model or person, to put the problem in plain words and not to name the expected answer. For a model that belongs in the tool's description.

## What kind of system this is

Information retrieval calls it **fetch and browse**. INEX, an academic evaluation program, ran it as a task from 2005: first rank the documents, then find in each one the place to start reading. Three parts of that work fit here.

- **The place to start has no end point.** The 2006 task says that returning a paragraph does not mean the reader should stop at the end of it.
- **A short form was tested.** In 2010 one task held results to 500 characters a document, for small screens and hit lists. Two sentences are about that size.
- **There is a stopping rule.** The 2010 measure assumes a reader gives up on a document after 300 characters that do not bear on the question. They call it tolerance to irrelevance.

In programming, the second step is **lazy loading**: hand over a small stand-in that knows where the full thing is, and load the full thing on first use. Both a plain-words web search and the packs returned that name.

The rule for when to leave one source for the next comes from the study of foraging animals, applied to information seeking by Pirolli and Card in 1995: leave when the current source yields less than the average of moving on.

## How a model could follow leads without losing its way

A proposal, not a decision. Each step returns something small, and the model chooses the next.

1. **Ask.** The model puts the problem in plain words. It gets a short list of leads: two sentences, book, page, section, and a reference it can hand back.
2. **Open.** It hands back one reference and gets that page. It may ask for the page before or after.
3. **Leave.** It moves to the next lead or stops.

Three limits keep it out of a rabbit hole:

- **The list of leads is closed.** Opening a page returns text and never more leads. The only way to get new leads is to ask a new question, so nothing leads on by itself.
- **Every return has a fixed size:** one list, or one page.
- **The reference outlives the text.** A page can be dropped from the context and fetched again by its reference, so the model needs to keep only its leads and what it learned. The server cannot clear a client's context; it can only make clearing safe.

Measured on five questions to `sw-arch`, 2026-12-27, in tokens:

| What comes back | Average |
|---|---|
| Eight full passages, as `retrieve` gives today | 3,444 |
| Eight leads of two sentences | 637 |
| One page of a book | 520 (largest 684) |

Eight leads and two opened pages come to about 1,700 tokens, half of what one plain retrieve costs now. The model also chose what it read.

## What a pack already holds

Checked against the five packs on 2026-12-27.

- Every chunk from a PDF has a page number. Most have a section. The page is the PDF's own count from 1, which can differ from the number printed on the page.
- Plain-text files (`.txt`, such as the Project Gutenberg copy of Strunk) have no pages. This is the uncommon case. There, the text around the passage stands in for the page.
- Each text chunk records where it starts and ends in its document, so the chunks before and after a passage can be found.
- Chunks overlap by 15%, and a chunk is filed under the page it starts on. Chunks joined end to end would repeat text, and a page's chunks are not exactly that page.
- Each source's file path is stored, so a page could also be read from the PDF itself. The five packs still hold paths under the old `~/stylerag` folder.

## Open questions

- **What does "read on" return?** The page, a run of pages, the section, or the text on either side.
- **Where does the text come from?** The pack's chunks, or the source file. The chunks travel with the pack; the file gives the page as printed.
- **How does a model ask?** A second tool beside `retrieve`, or a setting on it. Whichever it is, each passage needs a reference the model can hand back.
- **How is it switched on and off?** By the user when the server starts, or during a session.
- **Does it answer by itself?** The always-on form in the 2026-12-11 research would offer the short lookup on every turn. Whether that and this are one feature is not settled.

## Sources

- INEX 2006 retrieval tasks, Clarke, Kamps and Lalmas: https://e.humanities.uva.nl/publications/2006/clar_retr06.pdf
- Overview of the INEX 2010 Ad Hoc Track: https://e.humanities.uva.nl/publications/2010/arvo_over10.pdf
- Pirolli and Card, Information Foraging in Information Access Environments, CHI 1995: https://www.chi1995.chistatic.hosting.acm.org/proceedings/papers/ppp_bdy.htm
- Lazy Load: Fowler, Patterns of Enterprise Application Architecture, PDF p. 200, in the `sw-arch` pack
- Someone has built the first step for people: a local index of about 250 PDF books whose citations open the PDF at the page, https://dev.to/bsymbolic/book-library-a-local-rag-that-answers-from-my-own-pdfs-2h4 (search summary only, page not read)
