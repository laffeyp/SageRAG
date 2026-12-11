# StyleRAG: real usage and text fidelity — findings and directions

*2026-12-11. A working RAG system exists and runs from a clean clone. This collates what interactive use surfaced about how it should be used, and about how faithful a pack is to the book it was built from. It records measured numbers and names directions; it decides nothing.*

---

## 1. Two usages, not one

Interactive use separated two patterns that had been lumped together.

**Pull.** A real question goes in and real text comes back; the asker reads it and moves on. Whether a model calls `retrieve` as a tool or a person types in the REPL, the shape is the same: one deliberate query, substantial passages returned, cited. This is built and it works — the MCP `retrieve` tool and `stylerag repl`. It can return a lot of text because it answers one intentional question.

**Nudge.** No question triggers it; it rides along every turn, so it must be tiny — a sentence or two from the nearest point in the corpus, offered as a suggestion, framed softly ("things to consider"), not asserted as fact. Its job is to tilt the model's next-token distribution a little toward the corpus, not to answer. This does not exist.

The mistake was one format for both. The current block — many chunks, full text, the line "Use these passages as fact" — is a pull format. Fired on every turn it would bloat and degrade the context (lost-in-the-middle, Liu et al. 2023). Pull wants completeness; the nudge wants almost nothing. Same principle — bound the stochastic system to the static text — at opposite doses.

## 2. Text fidelity: a pack is not only the book

A pack built from PDFs mixes the book's own text with text a vision model wrote. At build time Docling extracts figures, and the captioner (Qwen2.5-VL) describes each one into a `figure_caption` chunk that is embedded and retrievable. Measured over the built packs (2026-12-11):

| Pack | chunks | paragraph | table | figure_caption | caption share | boilerplate captions |
| --- | --- | --- | --- | --- | --- | --- |
| books | 1883 | 1540 | 72 | 271 | 14% | 98 |
| git | 634 | 425 | 14 | 195 | 30% | 86 |
| sw-arch | 6244 | 4560 | 120 | 1564 | 25% | 455 |
| writing-focus | 1125 | 1125 | 0 | 0 | 0% | 0 |
| writing | 80 | 80 | 0 | 0 | 0% | 0 |

So 14–30% of a PDF pack is model-written captions, not the book. The plain-text packs are 0%. "Boilerplate captions" are those carrying the vision model's chatty framing — "The figure you've provided is a code snippet", "### Description:", "### Key Labels:" — 455 of them in sw-arch alone; these are plainly not the book and low value.

Three narrower faults sit under this:

- **Code listings captured as images.** A code snippet in the PDF was extracted as a figure and *described* by the vision model ("This code snippet shows how to create a message queue…") instead of transcribed. The chunk is a paraphrase of code, not the code.
- **Table-of-contents pages indexed as content.** A dot-leader contents page ("5.2 Circuit Breaker … 115") ranked first for a real query. A build-time filter (`is_toc_like`, `build.py`) now drops these, but the five packs on disk were built before it, so they still contain them until rebuilt.
- **Index / back-matter pages indexed as content.** A dense index page ("term, page; term, page") was returned for a DIP query. The dot-leader filter does not catch these; they have no leaders.

The core question this raises: can a pack return only the book's own text — no model-synthesized step — and can the source-vs-synthesis fraction be measured and reported per pack. Today it cannot be turned off, and the fraction is only measurable by hand, as above.

## 3. Presentation and honesty

The served block says "Use these passages as fact. Do not assert beyond them." The second sentence is honest; "as fact" overclaims — a pile of retrieved chunks is evidence, not fact, and the reader still has to reconcile it. Most RAG systems wrap retrieved text in a delimiter and an instruction like "answer from the context below, cite it, say if it is not there." The honest label is nearer that: this is what the corpus returned and here is what to do with it. Presentation should also differ by usage: pull shows full cited passages; the nudge shows a fragment under a soft heading.

## 4. Style packs want non-prescriptive prose

A style pack built from a rulebook (Strunk) teaches a model the rules — it over-indexes on "omit needless words" as an instruction — not the voice. For voice, the source should be a writer writing (narrative, essay), not prose about writing. This matches the prose-style map's rule: model the observed prose, not the stated rules.

## 5. Diagrams to Mermaid

Prompting the vision model for Mermaid instead of prose is possible — the captioner already sends each figure image to a VLM. The output is the model's reconstruction of the diagram, reliable on simple flowcharts and wrong on dense ones, and unverifiable against the source. It is generated text standing in for the book, the same problem as the captions, in a new shape — not a fix for fidelity.

## 6. Directions (to weigh, not yet chosen)

- **A fidelity measure.** Report per pack the share that is the book's own text versus model synthesis (captions), and surface it in `stylerag packs`. Makes section 2 a number the tool shows, not a hand count.
- **A caption policy.** Options: exclude figure captions from retrieval (keep them linked to the image, out of the text index); caption tersely by transcription with the VLM boilerplate stripped; or make captioning opt-in. Transcribe code listings as text rather than describe them. Each needs a rebuild of the PDF packs.
- **Widen the front/back-matter filter** to drop index pages, then rebuild the PDF packs once to apply the TOC and caption decisions together.
- **An honest block frame** for the served context, and a separate, minimal frame for the nudge.
- **The nudge mode.** Retrieve top-1 for the turn's input, keep the single best sentence (the sentence-scorer already does this), present it under "things to consider," cited, not as fact. ~30 lines on what exists.
- **Style sources.** Prefer non-prescriptive prose for style packs; note it in the style-pack guidance.

The pull path is real and usable now. The open work is fidelity (how much of a pack is the book) and the commentary mode below — not more retrieval machinery.

## 7. The commentary conception

The clearest reading of what a pack is for, most of the time, is commentary. The marginal notes in a philosophy volume are the model: a few sentences from the source set beside the matter at hand, trusted because they are the source's own words — not an answer, not an argument. The everyday value of a pack is that: a little real text placed next to the work.

This reframes the two usages, away from "knowledge versus style":

- **Targeted pull.** You know the pack and draw from it — a real question, several cited passages, substantial. You are driving. Built: the `retrieve` tool and the repl.
- **Commentary.** The default, minimal view — a few sentences from the collection, offered as a note. Not query-ranked grounding dressed as fact; a distillation of the shelf. A ten-sentence synthesis of twenty books is useful on its own, before any question.

So the split that matters is dose and presentation, not pack type. The `knowledge` and `style` labels name how a result is used downstream; they do not name the everyday thing, which is "a little commentary from your own books." The labels may not be the right top-level cut. That is open, not renamed.

Presentation carries this. The minimal mode must look like commentary — a soft heading (the word, or the book's name), the sentences, the source — not "KNOWLEDGE_CONTEXT … use as fact." The current block is a pull format; commentary needs its own, and the format is part of the meaning, not decoration.

Two directions follow, beside those in section 6:

- **A commentary format** for the minimal mode: heading, a few sentences, the source; never "as fact."
- **A pack's standing distillation**: a small, query-independent view of the whole collection — the ten-sentences-from-twenty-books — as the pack's default commentary, read before any question.

## 8. Modes, not types

Knowledge and style are the wrong top-level cut, because they do not fix the presentation, and presentation is most of the product. The result is part of a prompt, not a labeled block of text handed over; saying "this is a style" and pasting blocks of text does nothing. The real cut is the mode of use, and each mode sets its own presentation:

- **Interactive research.** A person drives: query the collection, read the passages, re-query, switch packs. This is the repl. Presentation: full cited passages, scannable.
- **Targeted lookup.** A precise pull from specific books, sized to the question and the chunk — a few exact passages dropped into a prompt. Presentation: the passages, cited, nothing around them.
- **Always-on hook, for error correction.** On every turn, small, the source text checks the model's generation against the books and corrects drift as it goes. This is not marginalia for interest; its job is to keep generation true to the text, constantly. Presentation: minimal, in a slot the model reads as correction, not as a block to quote.

The first two are pull at different sizes. The third is the different thing — standing grounding, always on, aimed at correction — and it is the one that must be tiny (section 1); its presentation decides whether it helps or just floods. Knowledge and style survive at most as a build-time hint about what a text is for, not as the user-facing category. The user-facing category is the mode.
