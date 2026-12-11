# Sprint 003 — heading-aware chunking

---

```yaml
---
id: 003
status: closed
phase: 1
pass_kind: functional
---
```

---

## scope

Author `stylerag/chunking.py`, the sole home for `heading_aware` chunking (per `WORKING_AGREEMENT.md` canonical home registry). It exposes a small `Chunk` dataclass (`text`, `char_start`, `char_end`, `section`) and a pure function `chunk_document(text, *, target_tokens, overlap=0.15, markdown=True) -> list[Chunk]` that implements spec §3: split markdown on ATX headings and carry each section's heading path as `section`; pack consecutive paragraphs into a chunk until the next paragraph would exceed `target_tokens`, then start the next chunk with an overlap of the trailing `overlap × target_tokens` tokens; split a paragraph larger than `target_tokens` on sentence boundaries, and a sentence larger than `target_tokens` on a hard token window; for non-markdown text (`markdown=False`) set `section=None` and pack by the same token rule from the top. Token counts use `tiktoken` `cl100k_base` (spec §3). The function is pure — it emits no signals and does no I/O; the build pipeline that calls it emits `SOURCE_CHUNKED`. Done when `tests/test_chunking.py` shows headings become section paths, chunks respect `target_tokens`, consecutive chunks overlap, an oversized paragraph splits on sentences, and plain text chunks with `section=None`.

---

## prerequisites

- Sprint 0 (vocabulary lock), 001 (schema), 002 (signal spine).

---

## context_files

- `sdd-kit-3/AGENTS.md` (read in full).
- `stylerag-spec.md` §3 (the chunking rules) and §1 (the `chunks` table columns `text`, `char_start`, `char_end`, `section` this maps to).
- `signals/0.1.json` (the `Chunk` entity; note `SOURCE_CHUNKED` is emitted by the build pipeline, not this module).
- `WORKING_AGREEMENT.md` (the `tiktoken` bridge note; the `.venv` interpreter; canonical home registry — `chunking.py` owns the chunker).
- `stylerag/schema.py` (the `chunks` columns the `Chunk` fields correspond to).
- `sdd-kit-3/example/src/wordcount/counter.py` (the house pattern for a pure, signal-free logic module).

The builder may read more of the kit but need not.

---

## bridge note

`tiktoken` is a new dependency (named in the stack). Confirm its real API against the installed version before using it — the call that returns the `cl100k_base` encoding and the method that counts tokens — and add a one-line `tiktoken` entry to `WORKING_AGREEMENT.md`'s "External SDK bridge mappings" replacing its "pending" note. Record `tiktoken` on the permitted-dependency list in the Signal Report.

---

## signal contract

### Emits

None. `chunk_document` is a pure function; `SOURCE_CHUNKED` is fired by the build pipeline (sprint for `stylerag/build.py`) when it calls the chunker. The Signal Report's `signal_trace` is empty.

### Consumes

- `stylerag-spec.md` §3; `signals/0.1.json` (the `Chunk` entity).

### Invariants

- Token counts come from `tiktoken` `cl100k_base`, independent of the embedding model (spec §3).
- No chunk's token count exceeds `target_tokens`, except an irreducible single sentence longer than `target_tokens`, which splits on a hard token window.
- `char_start < char_end`, both within `[0, len(text)]`; chunk starts are non-decreasing across the returned list.
- The module emits no vocabulary tags and does no file or network I/O.

---

## artifact contract

### Files created

- `stylerag/chunking.py`
- `tests/test_chunking.py`

### Files modified

- `WORKING_AGREEMENT.md` (the `tiktoken` bridge note).

### Content assertions

- `stylerag/chunking.py` defines `class Chunk` with fields `text`, `char_start`, `char_end`, `section` and `def chunk_document(text, *, target_tokens, overlap=0.15, markdown=True)`.
- `chunk_document` uses `tiktoken` `cl100k_base` for counting (not `str.split` or a character heuristic).
- `tests/test_chunking.py` exercises markdown heading sections, the `target_tokens` limit, overlap, oversized-paragraph sentence splitting, and plain-text chunking.

### Command exit codes

- `.venv/bin/python -m pytest tests/test_chunking.py -v` returns 0.
- `.venv/bin/python -m pytest` returns 0 (sprints 001–002 still pass).

---

## observation contract

`pass_kind: functional` — the proof is the chunker's behaviour on real input, asserted over the returned chunks (no UI, no signals).

### Input fixtures

- A markdown string with two ATX headings (e.g. `# Architecture` then `## Principles`) and several paragraphs under each.
- A markdown string with one paragraph longer than a small `target_tokens` (to force a sentence split).
- A plain-text string (no headings).

### Expected behaviour

- Chunks under `## Principles` carry `section == "Architecture > Principles"` (the heading path); chunks under `# Architecture` before the subheading carry `section == "Architecture"`.
- With a small `target_tokens`, every returned chunk's `cl100k_base` token count is `<= target_tokens` unless it is a single over-long sentence; no chunk silently exceeds it by packing an extra paragraph.
- Two consecutive chunks in the same section share a trailing/leading overlap of roughly `overlap × target_tokens` tokens (within a tolerance).
- A paragraph longer than `target_tokens` is split into multiple chunks on sentence boundaries, not mid-sentence (except the hard-window case).
- `chunk_document(plain_text, target_tokens=..., markdown=False)` returns chunks with `section is None`.
- Every chunk's `char_start`/`char_end` are valid offsets into the source text (within bounds, `start < end`, starts non-decreasing).

---

## done criteria

`stylerag/chunking.py` implements spec §3 `heading_aware` chunking with `tiktoken` `cl100k_base` counting, as a pure function returning `Chunk`s; `tests/test_chunking.py` proves the heading sections, the token limit, overlap, sentence splitting, and plain-text behaviour; the `tiktoken` bridge note is written.

---

## notes

- Knowledge packs use `target_tokens=800`, style packs `target_tokens=300` (spec §3); the function takes `target_tokens` as a parameter and the build pipeline passes the value by pack type. `overlap` defaults to `0.15` for both.
- `section` is the heading path joined (the spec's example is `"Architecture > Principles"`); choose a separator and keep it consistent. Record the choice in a module docstring.
- Sentence splitting can use a simple, dependency-free rule (split on `. ! ?` followed by whitespace/newline); do not add an NLP dependency. Record the rule.
- `Chunk` lives in `chunking.py` for now (one file); if a later sprint needs it elsewhere, a `types` module is the move, recorded then. Do not create one now.
- Do not author the build pipeline, embedder, or `SOURCE_CHUNKED` emission here. One concept: the chunker (hard rule 6).

---

## self-review checklist

- [x] Scope is concrete and bounded: one module plus its test, one concept (heading-aware chunking), verifiable by the §3 behaviours.
- [x] `context_files` covers what the builder must read, including spec §3 and the `tiktoken` bridge note.
- [x] Signal contract's `Emits` is empty and that is correct (the chunker is pure; the pipeline emits `SOURCE_CHUNKED`).
- [x] Artifact contract is gradable: the behaviours are concrete; the commands run under `.venv`.
- [x] Observation contract present: the §3 behaviours asserted over the returned chunks.
- [x] Sprint sweet spot honored: `chunking.py` + `test_chunking.py`, one concept.
