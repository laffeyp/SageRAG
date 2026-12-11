# Sprint 008 — figures stored and captioned; the diagrams become retrievable

---

```yaml
---
id: 008
status: closed
phase: 1
pass_kind: bridge
---
```

---

## scope

Make a book's figures retrievable. Add the `figures` table and a `kind` column on `chunks` to `stylerag/schema.py`; have `stylerag/extraction.py`'s `DoclingExtractor` also return each figure (PNG bytes, page, bbox, nearby caption); author `stylerag/captioning.py` — a `Captioner` interface with an Ollama vision-model adapter; and wire `build_pack` so that, per extracted figure, it stores the image under the pack directory, inserts a `figures` row, captions the image with the vision model into a `figure_caption` chunk that is embedded like any other (so it retrieves), links the figure to that chunk, and emits `FIGURE_CAPTIONED` — or emits `FIGURE_UNCAPTIONED` and keeps the figure if no captioner is available or the call fails. Done when `stylerag build` on the Kleppmann PDF stores its figures, captions them with a pulled Qwen-VL model, and a `retrieve`/FTS query finds a diagram by its caption. This sprint is deliberately cross-cutting (the figure feature spans extract → store → caption → chunk); it is one concept — a figure made findable. Text-chunk page/section provenance stays a later sprint; `kind` is added now because a `figure_caption` chunk must be marked.

---

## prerequisites

- Sprints 0, 001–007; vocabulary v0.2 locked.

---

## context_files

- `sdd-kit-3/AGENTS.md` (read in full).
- `stylerag-spec-round-2.md` §1.3 (figure captioning), §7 (the figure resource), §8 (the `figures` table and `chunks.kind`).
- `signals/0.2.json` (the `FIGURE_CAPTIONED`/`FIGURE_UNCAPTIONED` tags and their payloads; the `Captioner` operator; the `extract` category).
- `stylerag/schema.py`, `stylerag/extraction.py`, `stylerag/build.py`, `stylerag/embedding.py`, `stylerag/signals.py`; `tests/test_schema.py`, `tests/test_build_e2e.py`, `tests/test_extraction.py`.
- `WORKING_AGREEMENT.md` (the `.venv` interpreter; the `Captioner` canonical-home row; the adapters bridge section; tests run on real backends present).
- `BLACKBOARD.md ## Decisions` (the round-2 restart; the embedder/adapter pattern to mirror).

The builder may read more of the kit but need not.

---

## signal contract

### Emits

- `FIGURE_CAPTIONED` (`rel_path`, `page`, `caption_chars`, `model`) — per figure captioned by the vision model.
- `FIGURE_UNCAPTIONED` (`rel_path`, `page`, `reason`) — per figure kept but not captioned (no captioner, or the call failed).
- The existing build-run tags transitively.

### Consumes

- `signals/0.2.json` via the emitter; `stylerag.schema`, `stylerag.extraction`, `stylerag.embedding`.

### Invariants

- A `FIGURE_CAPTIONED` or `FIGURE_UNCAPTIONED` fires for every figure in `SOURCE_EXTRACTED.figure_count`; a figure is never silently dropped.
- A captioned figure's caption is a `chunks` row with `kind="figure_caption"`, embedded (one `vec_chunks` vector), and the `figures` row's `chunk_id` points to it.
- `captioning.py` imports without any vision backend; a missing/failed captioner yields `FIGURE_UNCAPTIONED`, not a crash.
- `signals/0.1.json` and `signals/0.2.json` are not modified.

---

## artifact contract

### Files created

- `stylerag/captioning.py`
- `tests/test_captioning.py`

### Files modified

- `stylerag/schema.py` — add the `figures` table (round-2 §8: `id`, `source_id`, `page`, `bbox`, `caption`, `image_path`, `chunk_id`) and a `kind TEXT` column on `chunks`.
- `stylerag/extraction.py` — `ExtractResult` gains `figures: list[FigureData]` (`image_png: bytes`, `page: int`, `bbox: str`, `caption: str`); `DoclingExtractor` fills it from the document's pictures; `TextExtractor` returns `[]`.
- `stylerag/build.py` — `build_pack(..., captioner=None)` (default `default_captioner()`); per figure: write the PNG under `pack_path.parent/"figures"/<n>.png`, insert a `figures` row, caption via the captioner, add a `figure_caption` chunk (embedded with the rest) and link it, emit `FIGURE_CAPTIONED` or `FIGURE_UNCAPTIONED`; set `kind` on every chunk written.
- `tests/test_schema.py` — expect the `figures` table and the `chunks.kind` column.
- `tests/test_build_e2e.py` — the stub build asserts `kind` is set on its chunks (no figures in the `.md` fixtures, so no FIGURE_* there).

### Content assertions

- `stylerag/captioning.py` defines `Captioner` (Protocol: `model`, `__call__(image_png, context) -> str`), `OllamaVLMCaptioner`, `StubCaptioner`, and `default_captioner()`.
- `OllamaVLMCaptioner.__call__` POSTs the image to Ollama's vision endpoint (stdlib `urllib`, base64 image) and returns the caption text.
- `schema.py` creates a `figures` table and `chunks` has a `kind` column.
- `tests/test_captioning.py` has a deterministic build test (a stub extractor yielding one figure + `StubEmbedder` + `StubCaptioner`) proving the figure is stored, captioned into a `figure_caption` chunk, embedded, and linked — with no Docling and no real VLM.

### Command exit codes

- `.venv/bin/python -m pytest tests/test_captioning.py -v` returns 0.
- `.venv/bin/python -m pytest` returns 0 (all prior sprints still pass; the Kleppmann and VLM integration tests skip if their backends are absent).

---

## observation contract

`pass_kind: bridge` on a real vision model. The proof is that a real diagram is captioned and retrievable.

### Setup

- Pull a vision model off Ollama: try `ollama pull qwen2.5vl:7b` (a Qwen-VL, the round-2 default); if that tag is unavailable, pull an available small VLM (`llama3.2-vision`, `minicpm-v`, or `moondream`) and record which. Verify Ollama's vision API live: `POST /api/generate` with `{"model": <vlm>, "prompt": "...", "images": ["<base64 png>"], "stream": false}` returns a `response` string.

### Driving steps (integration; skip if Ollama or the VLM is absent)

- Build a pack from the Kleppmann PDF with `DoclingExtractor`, `OllamaEmbedder("embeddinggemma-2:latest")`, and `OllamaVLMCaptioner(<vlm>)`.

### Expected behaviour

- `FIGURE_CAPTIONED` fires many times (the book has ~115 figures); `figures` table has that many rows, each with an `image_path` that exists on disk and a `chunk_id` to a `kind="figure_caption"` chunk.
- The `figure_caption` chunks are embedded (counted in `chunk_count`, one vector each) and retrievable: an FTS or vector query for a figure's subject returns its caption chunk.
- Any figure the model fails to caption is a `FIGURE_UNCAPTIONED` with a stored image, not a gap.

### Deterministic path (always runs)

- The stub figure test (above) proves the store→caption→chunk→link path with no network.

---

## done criteria

A book's figures are stored as images, captioned by a real vision model into embedded `figure_caption` chunks linked back to the images, and findable by a retrieval query; `FIGURE_CAPTIONED`/`FIGURE_UNCAPTIONED` account for every figure; the deterministic figure path passes without a VLM; the full suite passes.

---

## notes

- Ollama vision call: base64-encode the PNG, `POST /api/generate` with `images: [b64]` and a short prompt ("Describe this figure from a technical book for search: what it shows, its type (diagram/chart/table), and key labels."), `stream: false`; read `response`. Confirm the exact shape against the pulled model before relying on it, and record it in `WORKING_AGREEMENT.md`.
- Docling figures: each picture item exposes an image (e.g. `picture.get_image(doc)` → PIL, or `picture.image`) and provenance (page, bbox) and sometimes a caption; verify the installed-version API and record how you got the PNG bytes, page, and bbox.
- The caption prompt should include the figure's nearby caption text when present, so the model grounds its description.
- `default_captioner()`: return an `OllamaVLMCaptioner` with the configured VLM; if the project has no VLM configured, it may return `None`, and the build emits `FIGURE_UNCAPTIONED` for every figure (figures still stored). The CLI will later expose `--caption <adapter:model>` — not this sprint.
- Do not author the retrieval path, the figure MCP resource, OCR, or text-chunk page provenance here. One concept: figures stored, captioned, retrievable.

---

## self-review checklist

- [x] Scope names one concept — a figure made findable — though it crosses schema/extract/caption/build by the nature of the feature.
- [x] `context_files` covers the round-2 figure design, the v0.2 figure tags, and every file touched.
- [x] Signal contract: `FIGURE_CAPTIONED`/`FIGURE_UNCAPTIONED` are in `signals/0.2.json`; one fires per figure.
- [x] Artifact contract is gradable: the `figures` table, the `kind` column, the captioner surface, the deterministic figure test; commands run under `.venv`.
- [x] Observation contract: a real diagram captioned and retrievable on this machine; deterministic path VLM-free.
- [x] Sprint sweet spot: larger than two files because the figure feature is cross-cutting; held to one concept with each change minimal, and provenance/OCR/resource deferred.
