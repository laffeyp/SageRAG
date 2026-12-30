# Sprint 059 — Plain words, and a prompt at once

---

```yaml
---
id: 059
status: closed
phase: 6
pass_kind: functional
---
```

---

## scope

What a person reads says what each part does, and the REPL can be typed in while search starts.

---

## prerequisites

- 058

## context_files

- `sagerag/display.py`, `sagerag/cli.py`, `tests/test_display.py`, `README.md`

---

## signal contract

### Emits

- no new tag

### Invariants

- Nothing is downloaded that the command does not use.

---

## artifact contract

### Files created / modified

- `sagerag/display.py`, `sagerag/cli.py`, `tests/test_display.py`, `README.md`

### Content assertions

- No message says "loading models" or "downloading models".
- A download is announced with what each file is for, its name and its size.

### Command exit codes

- `.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0.

---

## observation contract

- Time from the command to the prompt, before and after.

---

## done criteria

A person who has never heard of an embedding model knows what is being downloaded and why.

---

## outcome (closed 2026-12-30)

The prompt appears in 0.5 s. It took about 6, while search started; search now starts behind it, and a question typed at once waits for what is left. A download names each part (embedding model, reranker, sentence pruner), with its file and size. A first version replaced those names with descriptions, which was worse. The files for `--compress` are fetched only when it is used.

Checking for the files over the network costs no time that could be measured, so nothing was changed there.

Rubber Duck Pass: no signal changed.

## notes

- "Model" now means a chat AI to most people. It stays only in `--embed`, which takes a model's name.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: the design's file list, plus the tests and call sites the change breaks.
