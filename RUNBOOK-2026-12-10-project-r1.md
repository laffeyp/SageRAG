# RUNBOOK — sagerag

*2026-12-10, round 1. The first runbook; no earlier round. Scope: this repository (`sagerag`). It does not override the working agreement or the method in `sdd-kit-3/`; where they differ, they win and this file is wrong, and the fix is a new round.*

| Owner | laffeyp |
| --- | --- |
| Last updated | 2026-12-27 |
| Last run end to end | 2026-12-11, clean-clone usability pass from the public repo: install on Homebrew Python, every CLI command, routed retrieval, and the style voice verified end to end (earlier, 2026-12-10 acceptance pass 13/13, `eval/acceptance.py`) |
| Scope | this repository |
| Depends on | Ollama (figure captioning only); otherwise self-contained |
| Method | `sdd-kit-3/` (Signal-Driven Development) |

**What this round sets down:** the first runbook, written after the productionization phase (sprints 015–030) closed and the files were laid out per the document-organization guide.

---

## Orientation

Read the whole of each file named here, unless a line says otherwise.

- **The method:** `CLAUDE.md` at the root loads it; it points at `sdd-kit-3/AGENTS.md`, the working agreement, read in full at session start.
- **The records:** `README.md`, `CLAUDE.md`, `WORKING_AGREEMENT.md`, and the decision log `BLACKBOARD.md`:
  ```
  grep -nE '^- \*\*[0-9-]{10} agent-resolved|^- \*\*[0-9-]{10} user' BLACKBOARD.md   # the decisions
  tail -n 80 BLACKBOARD.md                                                          # the recent record
  tail -n 60 LESSONS.md                                                      # lessons about the method
  ```
- **The current direction:** `process/planning/README.md` (the planning index) and the folders it marks open; the task cards under `process/tasks/`.
- **The code:** `sagerag/` (the package): `cli.py`, `build.py`, `retrieval.py`, `server.py`, `blocks.py`, `display.py`, `pack.py`, `reading.py`, `checking.py`, `docling_headings.py`, `titles.py`, `extraction.py`, `chunking.py`, `embedding.py`, `reranking.py`, `schema.py`, `signals.py`, `templates/`, `vocab/`, `vendor/`.
- **The evaluation:** `eval/` — `run.py`, `acceptance.py`, `build_questions.py`, `check_questions.py`, `sweep.py`, `depth.py`, and the question sets and `metrics.json`.
- **The vocabulary:** `signals/` — the locked signal tags; the live version is `signals/0.7.json`.

---

## Inventory

| Surface | Path |
| --- | --- |
| Package | `sagerag/` |
| Pack registry | `registry.json` (git-ignored, per directory) |
| Built packs | `packs/<name>/` (git-ignored; a pack built before 2026-12-27 stays in `packs/<name>.knowledge/` and is used from there): `pack.db`, `pack.json` |
| Source documents | `corpora/<name>/` (git-ignored; `eval/corpus.py` restores the free documents and checks the rest) |
| Corpus manifest | `corpus.json` |
| Last retrieve trace | `last_trace.json` (git-ignored) |
| Eval numbers | `eval/metrics.json`, `eval/acceptance.json` |
| Tests | `tests/` |

---

## Prerequisites

- macOS. Python 3.11 or later from Homebrew — the stock macOS and python.org builds cannot load the `sqlite-vec` extension. This machine runs Python 3.12.14.
- A virtual environment with the package installed (see "Build and install — local"). The embedder and reranker pull torch through `sentence-transformers`.
- Ollama, only for a pack added with `--captions`. This machine's Ollama serves `qwen2.5vl:7b`. Text-only packs do not need it.
- No accounts, no secrets. Everything runs locally. `HF_TOKEN` is optional; without it the model download prints an unauthenticated-rate-limit warning and still works.

---

## Pick a chapter

| Trigger | Chapter |
| --- | --- |
| First day on this repository | Orientation |
| "Does the current tree build a pack?" | Build and install — local |
| "Install the command from source" | Build and install — local |
| "Package it for distribution" | Packaging |
| "Edit source and try it" | Day-to-day development |
| "Run only the automated checks" | Tests only |
| "Measure retrieval quality" | — run `python eval/run.py`; see Tests only |
| A command failed | Troubleshooting |

---

## Build and install — local

From the repository root, in the virtual environment. No outside service is contacted except Ollama for captioning, and only when a pack has figures.

| # | Command | Exit | Notes |
| --- | --- | --- | --- |
| 1 | `python -m venv .venv` | 0 | Homebrew Python 3.11+. |
| 2 | `.venv/bin/pip install .` | 0 | Installs the `sagerag` console script and the pinned deps (`mcp<2`, `sentence-transformers`, `docling`, `pypdfium2`, `sqlite-vec`, `tiktoken`). Pulls torch. |
| 3 | `.venv/bin/sagerag --help` | 0 | Prints `usage: sagerag [-h] {check,add,remove,build,packs,inspect,query,open,repl,serve}`. |
| 4 | `.venv/bin/python eval/corpus.py` | 0, or 2 while a document you supply is missing | For the tests and the test questions only. Restores the free documents of `corpus.json` into `corpora/`, checks the rest, which are supplied by hand, and verifies each sha256. |
| 5 | `.venv/bin/sagerag add corpora/<name> --name <name> --profile <prose\|technical\|code>` | 0 | Registers the pack in `registry.json`. |
| 6 | `.venv/bin/sagerag build <name>` | 0 | Builds `packs/<name>/`; exit 2 only if the pack ends empty. |
| 7 | `.venv/bin/sagerag packs` | 0 | Lists built packs with chunk counts and build times. |

**Templates, direct query, compression.** A pack has no type; every pack is searched by the query. `--template FILE` on `query`, `repl` and `serve` sets the text around the passages: the file holds `{{passages}}`, and `{{pack}}` if wanted. A file that cannot be read or has no `{{passages}}` exits 1 before a model loads. The default is `sagerag/templates/commentary.txt`. `.venv/bin/sagerag query <pack> [question]` runs the served path and prints the cited block (omit the question for a read loop); no model generates. Compression is off by default; `.venv/bin/sagerag query ... --compress FLOOR` or `serve --compress FLOOR` (0–1, try 0.3–0.5) prunes each chunk to the answer with Provence's trained head, which needs the extra: `.venv/bin/pip install 'sagerag[compress]'` then `.venv/bin/python -m spacy download xx_sent_ud_sm`.

**Verification.** `sagerag packs` lists the pack with a non-zero chunk count. For a built pack, `chunks` equals `vec_chunks` in its `pack.db`. A single retrieve returns cited passages:

```
.venv/bin/sagerag serve &    # or drive retrieve() in-process; see Tests only
```

**Rollback.** A pack is derived output: delete `packs/<name>/` and rebuild. The source documents stay in `corpora/`.

**Last end-to-end run.** 2026-12-10: `python eval/acceptance.py` built and scored against all five packs, PASS 13/13; `eval/acceptance.json` holds the result.

---

## Packaging

SageRAG is a Python package, not a signed or notarized application; there is no release-signing step. To build a distributable wheel:

```
.venv/bin/pip install build
.venv/bin/python -m build        # writes dist/sagerag-0.1.0-*.whl and .tar.gz
```

`pyproject.toml` pins the dependencies and declares the `sagerag` console script. The locked vocabulary ships as package data (`sagerag/vocab/`), so an installed command finds it with no `PYTHONPATH`. What is verified: `pip install .` into a clean venv, then `sagerag --help`, `packs`, and `fetch --help` run from a non-repository directory (2026-12-09, sprint 019). The `python -m build` wheel path above is the standard command; it has not been run in this project yet, so run it before relying on it. **Rollback:** none needed; a wheel is an artifact, not an install.

---

## Day-to-day development

Run from source with `.venv/bin/python -m sagerag <command>`. Edit the package under `sagerag/`: the pipeline in `build.py`/`retrieval.py`, the adapters in `embedding.py`/`reranking.py`/`extraction.py`/`captioning.py`, the server in `server.py`, the CLI in `cli.py`. A code change needs no rebuild of a pack unless it changes chunking, embedding, or extraction, which the build detects (a profile or model change forces a fresh rebuild).

---

## Tests only

```
.venv/bin/python -m pytest -q -k "not through_real and not real_ollama and not kleppmann"   # fast, stub-backed; 343 passed (2027-01-01)
.venv/bin/python -m pytest -m through_real -q                                                # real backends; 17 tests; the whole-book page test takes minutes
.venv/bin/python eval/run.py                                                                  # score both packs; writes eval/metrics.json
.venv/bin/python -m pytest tests/retrieval/test_served_real.py::test_answer_present_in_served_block -v  # one real gate
```

The fast suite runs on stub embedders and needs no backend. The `through_real` suite loads the real Qwen3 embedder and the bge reranker and runs against the built packs; it skips loudly if a backend or a pack is absent.

---

## Working with the owner

Requests are recorded as task cards under `process/tasks/` before work starts, and decisions in `BLACKBOARD.md`. The method resolves most questions on three grounds (project, SDD practice, engineering practice) and records them; only the closed list of user-only questions waits on the owner (`sdd-kit-3/AGENTS.md`). A change stays as narrow as the request. Committed prose follows the writing standard: plain register, every sentence a fact, no tool or model attribution.

---

## Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| `sqlite3.OperationalError: ... enable_load_extension` | Interpreter cannot load extensions (stock Python) | Use a Homebrew Python 3.11+ venv |
| `sagerag build`: `FIGURE_UNCAPTIONED ... caption_failed` | Ollama down or the VLM model absent | Start Ollama and `ollama pull qwen2.5vl:7b`; the build continues, figures kept uncaptioned |
| `Warning: You are sending unauthenticated requests to the HF Hub` | No `HF_TOKEN` | Harmless; set `HF_TOKEN` to raise the download rate limit |
| A retrieve returns the fused order, not reranked, with a stderr line | torch or `sentence-transformers` absent | Install the deps; the server degrades loudly rather than crash |

**Known failures on the current tree (checked 2027-01-01):** the tests pass: 343 quick, and the real-backend tests. `eval/acceptance.py` was not run; its two README-recall checks will fail, because the README has not stated the recall figures since 2026-12-11.

---

## Rollback across chapters

- **A pack:** delete `packs/<name>/` and `sagerag build <name>`; the source stays in `corpora/`.
- **A document in a pack:** `sagerag remove <pack> <doc>`.
- **Code:** `git revert <commit>`; the history is one commit per piece of work.
- **The install:** `pip uninstall sagerag`.

---

## Escalation

Questions only the owner answers, from the method's closed list: product intent the documents do not contain; anything that spends money or needs a secret; outward-facing or irreversible acts (publishing, pushing); risk only the owner can accept. A newly found defect is recorded the same day in `BLACKBOARD.md` (a `drift` or an agent-resolved entry). On a bad retrieve, read `last_trace.json` (`sagerag inspect last`) first.

---

## Conventions

- The signal vocabulary is the contract; tags are never invented inline (`sdd-kit-3/AGENTS.md` hard rule 2).
- `BLACKBOARD.md` is append-only, newest entry last; `LESSONS.md` likewise.
- Documents are not edited in place once finished; a new round supersedes, the old round moves to a `superseded/` folder.
- Nothing committed is deleted; generated output (`packs/`, `build/`, `pack.db`) is git-ignored, not tracked.
- No emoji in committed files; no tool or model attribution in commits, PRs, or docs.
- Names do not change on a move, so citations resolve by `find . -name <file>`.

---

## References

- Inside the repository: `pyproject.toml`, `pytest.ini`, `corpus.json`, `eval/`, `process/planning/2026-12-09-productionization/`, `BLACKBOARD.md`, `sdd-kit-3/`.
- On runbook form: the project runbook guide the owner supplied; the document-organization guide that sets this repository's layout.

---

## Session startup

Paste at the start of a session. `CLAUDE.md` has already loaded the method; the method's own session-start list comes first.

```
# method: sdd-kit-3/AGENTS.md (read in full)
tail -n 80 BLACKBOARD.md                                                            # recent record, newest last
grep -nE '^- \*\*[0-9-]{10} (agent-resolved|user)' BLACKBOARD.md                    # the decisions
cat WORKING_AGREEMENT.md
cat process/planning/README.md                                               # the planning index; read the open folders
cat signals/0.7.json                                                         # the live locked vocabulary
# first session, also: tail -n 60 LESSONS.md
```
