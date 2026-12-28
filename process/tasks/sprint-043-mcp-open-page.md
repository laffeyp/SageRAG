# Sprint 043 — MCP: the packs named, and open_page with its limit

---

```yaml
---
id: 043
status: closed
phase: 5
pass_kind: functional
---
```

---

## scope

The tool description lists the packs. `retrieve` takes `top` and `sentences`. `open_page` returns a page, at most `--pages` for each question.

---

## prerequisites

- 042

## context_files

- `process/planning/2026-12-27-lookup-and-reading-on/DESIGN-2026-12-27-lookup.md`
- `sagerag/server.py`, `sagerag/reading.py`, the `mcp` bridge mapping

---

## signal contract

### Emits

- `TOOL_CALLED`, `PAGE_OPENED`, `PAGE_REFUSED`, `TOOLS_LISTED`

### Invariants

- With `--pages 0`, `open_page` is not listed and a call to it fails.

---

## artifact contract

### Files created / modified

- `sagerag/server.py`, `sagerag/cli.py`, tests

### Content assertions

- A wrong or missing pack name is answered with the names that exist.

### Command exit codes

- `.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0.

---

## observation contract

- A real client over stdio asks, opens pages until refused, asks again, and may open again.

---

## done criteria

A model can look something up without being told what to type.

---

## outcome (closed 2026-12-27)

The tool description lists every built pack and its documents. `open_page` is limited by `serve --pages`, 5 by default. A real client opened to the limit, was refused, asked again and could go on. Rubber Duck Pass: `opened` never passes `limit`, and returns to 1 after a new `QUERY_RECEIVED`. No anomaly.

## notes

- The count is per server process; over stdio that is one client.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: the design's file list, plus the tests and call sites the change breaks.
