# Sprint 015 — git and the durable home

---

```yaml
---
id: 015
status: closed
phase: 3
pass_kind: architecture
---
```

`pass_kind: architecture`, not `functional`: this sprint emits no runtime signal and establishes project structure (git, the durable corpora/packs home), mirroring the worked example's sprint 001 ("vocabulary lock + project scaffold"), a no-emission scaffold sprint the kit marks `architecture`. The kit's `pass_kind` set has no "infrastructure" kind; `architecture` is the scaffold/founding-act kind.

---

## scope

Put the project under git and move its source documents out of the job scratch directory, so nothing the project depends on dies when the Claude Code job is deleted. This is step 1 of `stylerag-productionization-design.md` §3 and the foundation the rest of phase 3 builds on (§1.1: source documents and built packs are permanent artifacts, never ephemeral).

One concept: version control plus a durable, git-ignored home for the heavy artifacts. `git init` at the project root; a `.gitignore` that keeps the ~500 MB `.venv`, the corpora (~120 MB of PDFs and text), the built packs (SQLite vector indexes), and the machine-local state out of history; the source documents copied from `/Users/peterlaffey/.claude/jobs/61da5de4/tmp/corpus*` into a durable `corpora/`, grouped by the pack that used them; and a first commit of the code, docs, signals, sprints, and tests. No behavior-code change: `stylerag/` is committed, not edited.

Done when `git status` is clean, `.gitignore` excludes the four heavy classes, every source document lives under `corpora/` (not only under `.claude/jobs/`), and the first commit contains the code and docs but none of the ignored bytes.

---

## prerequisites

- Sprints 0, 001–014; vocabulary v0.4 locked. Phase 2 closed. Style shelved.
- The source documents currently exist under `/Users/peterlaffey/.claude/jobs/61da5de4/tmp/corpus*` (verified 2026-12-09): `corpus/` (3 SWE PDFs), `corpus-git/progit.pdf`, `corpus-writing/elements-of-style.txt`, `corpus-writing3/` (3 writing texts), `corpus-sw10/` (10 architecture PDFs, 90 MB).

---

## context_files

- `sdd-kit-3/AGENTS.md` (read in full).
- `stylerag-productionization-design.md` §1.1 (persistence: nothing ephemeral; corpora and packs durable but git-ignored, only the manifest committed) and §3 step 1 (the done condition for this sprint).
- `BLACKBOARD.md ## Phase 3 roadmap` (sprint 015 line) and the `## Productionization log` entry "Changes on disk (no git repo …)".
- The source locations listed under prerequisites.
- `CLAUDE.md` (project) and `/Users/peterlaffey/.claude/CLAUDE.md` (global): commit messages carry no Claude attribution, no co-author trailer, no "generated with" footer, and no author-distinction phrasing.

---

## signal contract

### Emits

- None. This sprint runs no pipeline and emits no signal tag. The vocabulary files `signals/0.1.json`…`0.4.json` are committed unchanged.

### Invariants

- No `signals/*.json` is modified. The 33-tag v0.4 vocabulary is untouched.

---

## artifact contract

### Files created

- `.gitignore` at the project root, ignoring at least: `.venv/`, `corpora/`, `packs/`, `__pycache__/`, `*.pyc`, `*.db`, `*.jsonl`, `registry.json`, `last_trace.json`, `.DS_Store`.
- `corpora/` with the source documents copied from the job scratch dir, grouped by pack:
  - `corpora/books/` — the 3 SWE PDFs (`clean-code.pdf`, `design-patterns.pdf`, the Kleppmann DDIA PDF).
  - `corpora/git/` — `progit.pdf`.
  - `corpora/writing/` — `elements-of-style.txt`.
  - `corpora/writing-focus/` — `elements-of-style.txt`, `kings-english.txt`, `on-the-art-of-writing.txt`.
  - `corpora/sw-arch/` — the 10 architecture PDFs.
- `packs/` created as an empty, git-ignored directory (a `.gitkeep` is not committed, since `packs/` is ignored; the directory exists for later sprints to write into).

### Files committed (first commit)

- `stylerag/`, `tests/`, `signals/*.json` and `*-rationale.md`, `sprints/`, `plans/`, `BLACKBOARD.md`, `KIT_DIARY.md`, `WORKING_AGREEMENT.md`, `CLAUDE.md`, `stylerag-spec.md`, `stylerag-spec-round-2.md`, `stylerag-spec.html`, `stylerag-productionization-design.md`, `stylerag-productionization-review.md`, `sdd-kit-3/`, `.gitignore`.

### Content assertions

- `git rev-parse --is-inside-work-tree` prints `true`.
- `git status --porcelain` prints nothing (clean tree) after the commit.
- `git ls-files corpora packs .venv | wc -l` prints `0` (no ignored bytes tracked).
- `git check-ignore corpora packs .venv` lists all three.
- `ls corpora/sw-arch/*.pdf | wc -l` prints `10`; every source document from the five scratch corpus groups exists under `corpora/`.
- The first commit message names the change, not its author, and carries no Claude attribution or co-author trailer.

### Command exit codes

- `git log --oneline -1` returns 0 and shows the first commit.
- `.venv/bin/python -m pytest -k "not kleppmann and not real_ollama and not through_real"` returns 0 (the committed code still imports and the fast suite passes — this sprint changed no code).

---

## observation contract

### Deterministic (always runs; no network, no model)

- After `git init`, `.gitignore`, the `corpora/` copy, and the commit: assert the tree is clean (`git status --porcelain` empty), the three heavy directories are ignored (`git check-ignore`), no ignored bytes are tracked (`git ls-files corpora packs .venv` empty), and `corpora/sw-arch/` holds 10 PDFs.
- Assert the fast test suite still passes against the committed code, proving the commit did not drop or corrupt a source file.

---

## done criteria

`git status` is clean; `.gitignore` excludes `.venv/`, `corpora/`, `packs/`, and the machine-local state; every source document lives under `corpora/` grouped by pack; the first commit holds the code, docs, signals, sprints, and tests but none of the ignored bytes; the fast suite passes. Nothing the project depends on remains only under `.claude/jobs/`.

---

## notes

- No code in `stylerag/` is edited. If the fast suite fails, the cause is environmental, not this sprint's change; investigate before committing.
- The corpora are copied, not moved — the scratch originals stay until the job is deleted, so a copy error is recoverable.
- `corpora/` is git-ignored on purpose: the bytes (120 MB) do not belong in history (design §1.1). Sprint 016 adds the committed `corpus.json` manifest of URLs that makes `corpora/` reproducible; this sprint only makes it durable.
- The packs built in earlier phase-3 work still live in the job scratch dir and are not copied here — they are stale (built before the table-chunk, OCR, and reranker changes) and will be rebuilt durably once the incremental build (017) and the server pipeline (019) land. This sprint preserves the source documents, not the stale packs.

---

## self-review checklist

- [x] Scope is one concept: git plus a durable git-ignored home for the heavy artifacts.
- [x] `context_files` covers the design-doc step, the source locations, and the commit-attribution rules.
- [x] Signal contract: emits nothing; vocabulary untouched.
- [x] Artifact contract is gradable: the `.gitignore` classes, the `corpora/` grouping, the tracked-file checks, both command exit codes.
- [x] Observation contract: clean tree, ignored heavy dirs, no ignored bytes tracked, 10 PDFs under `corpora/sw-arch/`, fast suite green.
- [x] Sprint sweet spot: infrastructure only, no behavior code, proven by git and filesystem state.
