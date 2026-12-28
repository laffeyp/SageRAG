# Sprint 044 — MCP prompts, resources, active packs

---

```yaml
---
id: 044
status: closed
phase: 5
pass_kind: functional
---
```

---

## scope

One resource and one prompt per built pack. Choosing a prompt makes the pack active; `retrieve` without `packs` searches the active packs.

---

## prerequisites

- 043

## context_files

- `process/planning/2026-12-27-lookup-and-reading-on/DESIGN-2026-12-27-lookup.md`
- `sagerag/server.py`, `signals/proposals.json`

---

## signal contract

### Emits

- `RESOURCE_LISTED`, `RESOURCE_READ`, `PROMPT_LISTED`, `PROMPT_ACTIVATED`, `SESSION_PACKS_CHANGED`

### Invariants

- Packs named in a call win over active packs.

---

## artifact contract

### Files created / modified

- `sagerag/server.py`, tests

### Content assertions

- The five proposals are marked ratified.

### Command exit codes

- `.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0.

---

## observation contract

- A real client lists and reads a resource, gets a prompt, and retrieves with no `packs`.

---

## done criteria

A client can offer the packs to its user.

---

## outcome (closed 2026-12-27)

One prompt and one resource per pack. The five proposals held since v0.1 are ratified. A real client read a resource, chose a prompt, and then retrieved without naming a pack. Rubber Duck Pass: `SESSION_PACKS_CHANGED` follows `PROMPT_ACTIVATED`, and only when the set changed. No anomaly.

## notes

- Pages are not offered as resources, because that would go round the limit.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: the design's file list, plus the tests and call sites the change breaks.
