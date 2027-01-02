# Sprint 076 — Qwen's embedding model gets its query instruction through Ollama

---

```yaml
---
id: 076
status: closed
phase: 6
pass_kind: functional
---
```

---

## scope

Qwen's card says that each query must come with an instruction and a document with none. The sentence-transformers adapter does this. Through Ollama the query goes bare: `/api/embed` adds nothing, and `qwen3-embedding` in Ollama's registry has no template.

Done when `--embed ollama:qwen3-embedding` sends the instruction with a query. Item 3 of the review.

---

## prerequisites

- 071

## context_files

- `sdd-kit-3/AGENTS.md`
- `process/planning/2027-01-01-core-against-best-practice/REVIEW-2027-01-01-core.md`
- `sagerag/inference/embedding.py`, `tests/inference/test_embedding.py`

---

## what to do

1. `OllamaEmbedder.embed_query` puts the instruction before the query when the model is `qwen3-embedding`, at any tag (`qwen3-embedding:0.6b`) and under any owner (`someone/qwen3-embedding:8b`). The text is the one the model ships for sentence-transformers, to the character:

   `Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery:` and then the query, with no space between.
2. The instruction is a constant at the top of the file, with where it comes from.
3. Any other model gets the query as it is. Documents are never given an instruction.
4. Tests, with no Ollama running: what is sent for a query and for a document, for `qwen3-embedding`, with a tag, with an owner, and for `nomic-embed-text`.

## what must stay so

- The sentence-transformers adapter.
- A pack built through Ollama before this. Only the query changes, so it need not be built again.

---

## signal contract

### Emits

- no new tag

### Invariants

- The signals of a build and of a search keep their fields and order.

---

## artifact contract

### Files created / modified

- `sagerag/inference/embedding.py`, `tests/inference/test_embedding.py`

### Content assertions

- The instruction stands in the file once.

### Command exit codes

Run from the root of the working copy, with `PYTHONPATH=$PWD`:

- `/Users/peterlaffey/sagerag/.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"` returns 0
- `/Users/peterlaffey/sagerag/.venv/bin/lint-imports` returns 0
- `/Users/peterlaffey/sagerag/.venv/bin/ruff check sagerag` and `/Users/peterlaffey/sagerag/.venv/bin/mypy sagerag` return 0
- `scripts/raw_strings.py` reports 0

---

## observation contract

- Kept by the supervisor after merging: the constant is compared with `prompts["query"]` of the installed model, and the real Ollama tests are run.

---

## done criteria

Every check above passes.

---

## outcome (closed 2027-01-02)

The instruction equals `prompts["query"]` of the installed model. `qwen3-embedding` is not installed in Ollama here, so no real query was sent. A model pulled under another name, such as `hf.co/Qwen/Qwen3-Embedding-0.6B-GGUF`, gets no instruction. `nomic-embed-text` asks for its own prefixes and has none either.

Rubber Duck Pass: no signal is touched.

---

## self-review checklist

- [x] Scope names one concept with a verifiable result.
- [x] `context_files` covers the design and every module changed.
- [x] `Emits` lists only tags in `signals/0.7.json`.
- [x] Assertions and exit codes can be checked by command.
- [x] Observation contract present.
- [x] Size: one concept, its test, and the call sites it breaks.
