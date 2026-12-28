# Sprint 036 — readable terminal output

---

```yaml
---
id: 036
status: closed
phase: 4
pass_kind: functional
---
```

---

## scope

Make what `sagerag` prints at a terminal readable, by published practice: clig.dev, no-color.org, git's pager defaults, and the Rich library. A pipe still gets the plain text.

## prerequisites

- 035

## context_files

- `sagerag/cli.py`, `sagerag/blocks.py`, `sagerag/embedding.py`, `sagerag/reranking.py`
- https://clig.dev, https://no-color.org, https://rich.readthedocs.io, `git help config` (`core.pager`)

## signal contract

### Emits

- No new tag. `build` reads its progress from the signals it already emits.

### Invariants

- The MCP server's output and the filled template do not change.

## artifact contract

- Created: `sagerag/display.py`, `tests/test_display.py`. Modified: `sagerag/cli.py`, `sagerag/embedding.py` (one constant), `pyproject.toml` (`rich>=13,<16`).
- `.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0.

## observation contract

- In a 100-column terminal, `repl` shows no Hugging Face warning, wraps prose at 88 columns, shows no raw Markdown, and opens the pager when the passages overflow the screen.
- `sagerag query sw-arch "circuit breaker"` in a pipe prints the same bytes as before the sprint, and nothing on stderr.

## done criteria

A person can read the output; a script sees no change.

## outcome (closed 2026-12-27)

Both observations hold. The quick suite is 169 passed, 11 of them new. The decisions are in `BLACKBOARD.md`.

## self-review checklist

- [x] One concept; no new tag; assertions checkable by command; observation contract present.
