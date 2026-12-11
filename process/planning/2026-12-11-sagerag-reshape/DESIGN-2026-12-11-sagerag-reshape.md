# SageRAG reshape: a pack is text, presentation is a template

*2026-12-11. The name is SageRAG; the shape should match. Today a pack is typed `knowledge` or `style`, and the type routes both retrieval and a fixed presentation (`KNOWLEDGE_CONTEXT … use as fact` or `STYLE_CONTEXT`). That split was found not to name the real thing: the result is part of a prompt, and the user's prompt — not a built-in type — decides what the text is for (`process/planning/2026-12-11-rag-usage-and-fidelity/`, section 8). This reshapes the current code into that: a pack is text, retrieval is one path, and presentation is a template with a commentary default.*

---

## Target shape

- **A pack is text.** `sagerag add <dir> --name N` registers a folder; there is no required `knowledge`/`style` type. Build extracts, chunks, and embeds as now. `pack.json` keeps an optional free label, not a behavior switch.
- **One retrieval path.** Query-ranked: dense plus keyword, fused, reranked, top-k, with the existing `--compress` and `--sentences`. No per-type branch, and no query-independent sampling (that was the style mode; it is dropped, not hidden).
- **One presentation, a template.** The retrieved passages are folded into a template. The default template is the commentary format — a heading, then each passage with its citation. `--template FILE` overrides it with the user's own file, which carries a marker where the passages go. The served block, and each `retrieve` part, is the filled template. `KNOWLEDGE_CONTEXT`/`STYLE_CONTEXT` go away; there is one block.
- **The prompt decides the use.** "Use as fact" or "write in this voice" is text the user puts in their template. The system stays agnostic — it concatenates its passages into the text the user chose.

What this is not: new retrieval machinery. It is removing the type switch and making the one thing it does — concatenate real text into a prompt — explicit and shaped.

## Sprints

Each is one concept, at most two files plus its test, and lands with the dual contract. The vocabulary moves first, because the strict emitter rejects tags it changes before the code may emit them (hard rule 2).

| # | Sprint | Scope | Files |
| --- | --- | --- | --- |
| 031 | Vocabulary v0.6 | Retype `CONTEXT_BLOCK_BUILT.block_kind` to one value and drop the `KNOWLEDGE_CONTEXT`/`STYLE_CONTEXT` pair; change `pack_type` from `enum[knowledge\|style]` to an optional free label (or drop it from payloads); retire the `profile` tags and the style-only conditional. Rationale doc; `signals.py` default and `build.py` `VOCAB_VERSION` to 0.6; the decision in `LOG.md`. v0.5 stays on disk. | `signals/0.6.json`, `signals/0.6-rationale.md`, `sagerag/signals.py`, `sagerag/build.py` |
| 032 | One presentation | Replace the two block builders with `fill_template(passages, template)`; ship the default commentary template (heading, then `[n] citation` + text). No "use as fact". | `sagerag/blocks.py`, `sagerag/templates/commentary.txt` |
| 033 | The `--template` parameter | `query`, `serve`, `repl` take `--template FILE`; retrieval loads it and fills it, default when unset; a template with no passage marker errors cleanly. | `sagerag/cli.py`, `sagerag/retrieval.py` |
| 034 | One retrieval path | Remove the style query-independent branch; every pack is query-ranked; the server returns one filled-template part per pack. Update the retrieval and style-pack tests to the single path. | `sagerag/retrieval.py`, `sagerag/server.py` |
| 035 | A pack is text | `add` drops the required type (an optional `--for` label at most); `build.py` writes the label in `pack.json`, not a behavior type; the registry follows. | `sagerag/cli.py`, `sagerag/build.py` |

Order: 031 sets the contract; 032 and 033 build the one presentation and its knob; 034 collapses retrieval onto it; 035 removes the last trace of the type. After 035, `knowledge` and `style` exist nowhere in the user-facing surface.

## Follow-ons, not in this reshape

- **Commentary as the always-on form.** A preset — top-1 or two, `--sentences 2`, the commentary template — as the default minimal dose for a hook. Builds on 032–033.
- **Fidelity.** A caption policy (keep figure captions out of the text index, or transcribe tersely), one rebuild of the PDF packs to apply it with the table-of-contents filter, and a book-vs-synthesis number in `sagerag packs`. A quarter of each PDF pack is vision-model captions today; this is the larger quality work and stands on its own.

## Open question for 031

Whether `pack_type` becomes a free label or is dropped from the payloads entirely. Dropping it is cleaner but loses the record of what a pack was built for; a free label keeps a hint without switching behavior. Decided in the vocabulary sprint, on the grounds, and recorded.

## Test packs: a well-rounded, cross-discipline pack

The packs today are single-domain. To test the commentary mode and cross-discipline transfer, assemble a mixed one:

- **white** — E.B. White's essays, one writer alone.
- **a writing book that is not *The King's English*** — Quiller-Couch's *On the Art of Writing* or Strunk's *Elements of Style*, both already fetched. *The King's English* reads strangely and is set aside.
- **a poetry book** — a public-domain volume.
- **the top software-architecture books** — Designing Data-Intensive Applications, Clean Code, and one more (Clean Architecture or Designing Distributed Systems).
- **mixed** — one pack of all of the above: a writer, a craft book, poetry, and the core software books.

Sourcing, plainly: the public-domain pieces (Quiller-Couch, Strunk, a Gutenberg poetry book) go in `corpus.json` and `fetch` restores them. The copyrighted ones are local files, verified by sha256, never fetched — E.B. White died in 1985, so his essays have no redistributable source, and the software books are already `local` entries. The mixed pack builds once those local files are in place. These are fixtures for the reshape; build them after sprint 033 so the commentary template presents them.

## Why a mixed pack is interesting — the theory

Retrieval matches by meaning, and meaning crosses domains. A single-domain pack conditions generation within its field; a mixed pack lets a query pull the nearest passage from any field, so a software question can surface a line from White on clarity, or a poem on compression. The embedding space places "omit needless words" and "keep the design simple" near each other because they share an abstraction, not a vocabulary.

That is the point, not a side effect. The value of commentary on a mixed pack is the apt, surprising juxtaposition — a gloss from a different shelf — which is analogical transfer: the structural echo between fields. The sw-arch pack already shows one unprompted, where the Circuit Breaker pattern is explained through the electrical fuse. A cross-discipline corpus makes those echoes retrievable on purpose.

The honest limit: similarity also produces false transfers, a surface word-match that is not apt, and a mixed pack, with more unrelated candidates, produces more of them. So the mixed pack runs higher-variance — more real hits and more noise. The small commentary dose is what makes that bearable: you read a sentence or two, take the hit, drop the miss. The format and the mode carry as much weight as the corpus.
