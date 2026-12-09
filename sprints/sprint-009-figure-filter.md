# Sprint 009 — drop non-content figures (logos, icons) before captioning

---

```yaml
---
id: 009
status: closed
phase: 1
pass_kind: bridge
---
```

---

## scope

Stop decorative images from polluting a pack. Turn on Docling's picture classification in `stylerag/extraction.py`, read each picture's class, and split pictures into content figures (charts, flow diagrams, photographs, engineering/chemistry drawings) and decoratives (`logo`, `icon`, `bar_code`, `qr_code`, `signature`, `stamp`, `page_thumbnail`). `ExtractResult.figures` holds only content figures; a new `ExtractResult.decoratives` lists the dropped ones with page and class. `build_pack` emits `FIGURE_SKIPPED(rel_path, page, reason=<class>)` per decorative and neither stores nor captions it; `SOURCE_EXTRACTED.figure_count` is the content count. Done when a rebuild of the Kleppmann PDF emits `FIGURE_SKIPPED reason=logo` for the O'Reilly logo, the `figures` table and the `figure_caption` chunks contain no decorative images, and captioned+skipped accounts for every picture Docling found. This sprint also cuts the vocabulary over to v0.3.

---

## prerequisites

- Sprints 0, 001–008; vocabulary v0.3 locked (`signals/0.3.json`).

---

## context_files

- `sdd-kit-3/AGENTS.md` (read in full).
- `signals/0.3.json` (the new `FIGURE_SKIPPED` tag, its payload, the `Extractor` emitting it, the ordering).
- `stylerag/extraction.py` (where classification goes), `stylerag/build.py` (figure handling), `stylerag/captioning.py`, `stylerag/signals.py`.
- `WORKING_AGREEMENT.md` (the `.venv` interpreter; the Docling bridge mapping; the Extractor canonical home).
- `BLACKBOARD.md ## Decisions` (the 2026-12-05 user mandate and the v0.3 evolution).
- Docling enrichments docs: `https://docling-project.github.io/docling/usage/enrichments/` (the `do_picture_classification` / `DocumentFigureClassifier`).

The builder may read more of the kit but need not.

---

## signal contract

### Emits

- `FIGURE_SKIPPED` (`rel_path`, `page`, `reason`) — per dropped decorative picture; `reason` is the classifier class.
- The existing figure tags (`FIGURE_CAPTIONED`/`FIGURE_UNCAPTIONED`) and build-run tags, over content figures only.

### Consumes

- `signals/0.3.json` via the emitter; `stylerag.extraction`, `stylerag.captioning`, `stylerag.schema`.

### Invariants

- For each source, `len(FIGURE_CAPTIONED) + len(FIGURE_UNCAPTIONED) == SOURCE_EXTRACTED.figure_count` (content figures), and `FIGURE_SKIPPED` count == the decoratives dropped; the three together equal the total pictures Docling found.
- A decorative picture is not written to `figures`, not captioned, and not a `figure_caption` chunk.
- The vocabulary cutover: `signals.py` defaults to `signals/0.3.json` and `build.py` sets `VOCAB_VERSION="0.3"`. `signals/0.1.json`, `0.2.json`, `0.3.json` are not modified.

---

## artifact contract

### Files modified

- `stylerag/extraction.py` — build the Docling converter with `do_picture_classification=True`; per picture, read its classification class (verify where the label lives — `PictureItem.meta.classification` or the annotations — against docling-core 2.109.0, and record it in `WORKING_AGREEMENT.md`); put content pictures in `ExtractResult.figures` and decoratives in a new `ExtractResult.decoratives: list[DecorativeFigure]` (`page: int`, `reason: str`). The decorative class set is a module constant.
- `stylerag/build.py` — after `SOURCE_EXTRACTED`, emit `FIGURE_SKIPPED(rel_path, page, reason)` for each `result.decoratives`; `figure_count` on `SOURCE_EXTRACTED` is `len(result.figures)`; content figures are stored/captioned as before.
- `stylerag/signals.py` — `DEFAULT_VOCABULARY_PATH = "signals/0.3.json"`.
- `tests/test_captioning.py` / `tests/test_extraction.py` — update for the content/decorative split; add the deterministic and integration assertions below.

### Content assertions

- `stylerag/extraction.py` defines the decorative class set and `ExtractResult.decoratives`; the Docling converter enables `do_picture_classification`.
- `build.py` emits `FIGURE_SKIPPED` per decorative and excludes decoratives from `figures`/captioning.
- `grep -n "0.3.json" stylerag/signals.py` shows the default cutover; `VOCAB_VERSION = "0.3"` in `build.py`.

### Command exit codes

- `.venv/bin/python -m pytest tests/test_captioning.py tests/test_extraction.py -v` returns 0 (integration tests skip if Docling/Ollama/VLM absent).
- `.venv/bin/python -m pytest` returns 0.

---

## observation contract

The proof is that the logo no longer gets into the pack.

### Deterministic (always runs)

- A stub extractor returning one content figure and one decorative (`page=1, reason="logo"`): assert `FIGURE_SKIPPED reason=logo` fired for the decorative, that it has no `figures` row and no `figure_caption` chunk, and that the content figure is captioned and stored.

### Integration (skip if Docling/Ollama/VLM absent)

- Rebuild the Kleppmann PDF. Assert: at least one `FIGURE_SKIPPED` with `reason` in the decorative set (the O'Reilly logo); `SOURCE_EXTRACTED.figure_count` is less than the sprint-008 count of 115 (decoratives removed); `len(FIGURE_CAPTIONED)+len(FIGURE_UNCAPTIONED) == figure_count`; and no `figure_caption` chunk's text is a description of the publisher logo (assert no stored `figures` row is classified decorative — simplest: every `figures` row came from a content figure). A real content diagram is still captioned and retrievable.

---

## done criteria

Decorative pictures are dropped by Docling's classifier with a `FIGURE_SKIPPED` trace and never stored, captioned, or indexed; content figures are unaffected; the Kleppmann rebuild no longer indexes the O'Reilly logo; the vocabulary is cut over to v0.3; the full suite passes.

---

## notes

- Keep classes the classifier is unsure of (or an "other"/unknown class) as content — err toward keeping a real figure over dropping it; only the named decorative classes are dropped. Record the kept-vs-dropped rule.
- `do_picture_classification=True` adds a model and time to extraction; it runs during the existing Docling conversion, so it does not add a separate pass. Note the added time if material.
- Do not change the captioner, the retrieval path, or add OCR/provenance here. One concept: filter non-content pictures.
- The captioning-throughput follow-up (sprint 010) is separate; do not tackle it here.

---

## self-review checklist

- [x] Scope is one concept: drop non-content pictures via Docling's classifier, with a `FIGURE_SKIPPED` trace.
- [x] `context_files` covers v0.3, the Docling classifier docs, and the files changed.
- [x] Signal contract: `FIGURE_SKIPPED` is in `signals/0.3.json`; the content/decorative counts reconcile to the total pictures.
- [x] Artifact contract is gradable: the classification enable, the split, the v0.3 cutover greps; commands run under `.venv`.
- [x] Observation contract: the O'Reilly logo is dropped and not indexed, proven on a rebuild; a content figure still captioned; deterministic path VLM-free.
- [x] Sprint sweet spot: `extraction.py` + `build.py` (+ the signals-default one-liner and tests), one concept.
