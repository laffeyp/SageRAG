# Sprint 056 — Read scans with the Mac's own recognizer

---

```yaml
---
id: 056
status: closed
phase: 6
pass_kind: functional
---
```

---

## scope

On a Mac, a scanned book is read by Apple's recognizer, which Docling supports and picks first when it is installed.

---

## prerequisites

- 055

## context_files

- `pyproject.toml`, `sagerag/extraction.py` (`_pdf_needs_ocr`), `sagerag/checking.py`
- Docling 2.156.0, `models/stages/ocr/auto_ocr_model.py`: on macOS it tries `ocrmac`, then the others

---

## signal contract

### Emits

- no new tag

### Invariants

- A book with text of its own is not read by recognition.
- Other systems keep the recognizer they had.

---

## artifact contract

### Files created / modified

- `pyproject.toml`, `sagerag/checking.py`, `README.md`

### Content assertions

- `pyproject.toml` asks for `docling[ocrmac]`; Docling's own marker limits that package to macOS.

### Command exit codes

- `.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0.

---

## observation contract

- Time and accuracy against pages whose text is known, for both recognizers.
- The three scanned books of `pdfs` taken out and built again.

---

## done criteria

A scanned book takes minutes, not hours.

---

## outcome (closed 2026-12-30)

| 30 pages of known text, as pictures | RapidOCR | Apple |
|---|---|---|
| Time for a page | 4.1 to 8.8 s | 0.4 to 0.9 s |
| Words of the book found | 90 to 96% | 94 to 98.5% |
| Words read that are right | 97 to 99% | 98 to 99% |

The three scanned books of `pdfs`, 1,421 pages, were built again in 8 minutes, with other work running. Each has slightly more text than before.

Rubber Duck Pass: three read, three chunked, 80 unchanged.

## notes

- Recognition stays a choice for the whole book. In the other 80 books, 85 pages are pictures with no text, and most are covers.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: the design's file list, plus the tests and call sites the change breaks.
