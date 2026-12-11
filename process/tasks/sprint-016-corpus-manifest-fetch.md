# Sprint 016 — corpus manifest and `stylerag fetch`

---

```yaml
---
id: 016
status: closed
phase: 3
pass_kind: functional
---
```

---

## scope

Make the source corpora reproducible. Add a checked-in `corpus.json` at the project root — the source of truth for every pack's documents at document grain (pack → documents → `path`, `title`, `sha256`, `source`) — and a `stylerag fetch` command that restores the git-ignored `corpora/` from it, verifying each file's sha256 after download and flagging a mismatch rather than trusting the transfer. This is step 2 of `stylerag-productionization-design.md` §3 (§1.1-1.2: source documents are permanent and reproducible, not hoarded bytes).

One concept: the corpus is reproducible from a manifest of URLs. The `add`-at-document-grain change the roadmap first grouped here is deferred to sprint 018, because it is a separate concept touching `cli.py`'s registry and belongs with the `remove` command (hard rule 6: ≤2 files / one concept).

Done when `corpus.json` lists all 18 documents across the five packs with a verified source for each (a URL where a legitimate one exists; `local` for the one with none), and deleting a document from `corpora/` then running `stylerag fetch` restores it from its URL with a matching sha256.

---

## prerequisites

- 015 (git + durable `corpora/`).

---

## context_files

- `sdd-kit-3/AGENTS.md`.
- `stylerag-productionization-design.md` §1.1-1.2, §3 step 2.
- `stylerag/cli.py` — the subcommand pattern (`_cmd_*`, `sub.add_parser`, `main`), and that `fetch` is a corpus command, not an ingest/retrieve one.
- `signals/0.4.json` — the live vocabulary; confirm `fetch` needs no tag (see signal contract).
- `BLACKBOARD.md ## Decisions` — the 2026-12-08 corpora entry (Gutenberg ids 37134/75439/17470; Books-3 for sw-arch) and the 2026-12-09 phase-3 roadmap.

---

## signal contract

### Emits

- None. `fetch` provisions inputs; it is not part of the build or retrieve behavior the vocabulary (v0.4) describes, so it emits no signal and adds no tag. Agent-resolved decision recorded at close. The vocabulary files are unchanged (33 tags, v0.4).

### Invariants

- No `signals/*.json` modified. No new tag.

---

## artifact contract

### Files created

- `corpus.json` — the manifest. Five packs (`books`, `git`, `writing`, `writing-focus`, `sw-arch`), 18 documents, each with `path`, `title`, `sha256`, `source`.
- `stylerag/corpus.py` — `load_manifest`, `sha256_file`, `_download`, `FetchResult`, `fetch_corpus`.
- `tests/test_corpus.py`.

### Files modified

- `stylerag/cli.py` — add the `fetch` subcommand (`--manifest`, `--corpora-dir`) and `_cmd_fetch`.

### Content assertions

- `corpus.json` validates as JSON; `packs` has five entries; the document count is 18; the Kleppmann book's `source.kind` is `local`.
- `stylerag/corpus.py` defines `fetch_corpus(manifest, corpora_dir, report)` returning a `FetchResult` whose `exit_code()` is 0 (all present/fetched), 2 (mismatch or missing-local), or 1 (failure).
- `stylerag/cli.py` registers a `fetch` subparser routed to `_cmd_fetch`.

### Command exit codes

- `.venv/bin/python -m pytest tests/test_corpus.py -q` returns 0.
- `.venv/bin/python -m pytest -k "not kleppmann and not real_ollama and not through_real"` returns 0.

---

## observation contract

### Deterministic (always runs; no network — `corpus._download` monkeypatched)

- A present, hash-matching file is skipped, not re-downloaded (`test_present_file_is_skipped_not_downloaded`).
- A URL document is downloaded and its sha256 verified (`test_url_document_downloaded_and_verified`).
- A download whose bytes differ from the manifest sha256 is flagged `mismatch`, exit 2 (`test_hash_mismatch_is_flagged`).
- A `local` document absent from disk is reported `missing_local`, exit 2, no exception (`test_local_source_missing_is_reported_not_fatal`).
- `corpus.json` matches the files in `corpora/` — every document present with a matching sha256 (`test_project_manifest_matches_disk`, skipped if `corpora/` is unpopulated).

### Real (gated, `through_real`; excluded from the fast run)

- `stylerag fetch` really downloads one Gutenberg text to a temp dir and its sha256 matches the manifest (`test_fetch_real_gutenberg_text`). Confirmed additionally by hand: deleting `corpora/writing/elements-of-style.txt` and running `stylerag fetch` restored it from `https://www.gutenberg.org/cache/epub/37134/pg37134.txt` with a matching hash (`present 17 fetched 1`, exit 0).

---

## done criteria

`corpus.json` is the document-grain source of truth for all five packs; `stylerag fetch` restores `corpora/` from it and verifies every file's sha256; a deleted document is restored from its URL. The one document with no legitimate free source (the Kleppmann book) is marked `local` and reported, not fetched.

---

## notes

- Source URLs verified live 2026-12-09: Books-3 raw (`raw.githubusercontent.com/GunterMueller/Books-3/master/<file>`) for the ten `sw-arch` books and the two `books` PDFs that have a copy there (Clean Code, Design Patterns); Project Gutenberg (`/cache/epub/<id>/pg<id>.txt`) for the three writing texts; the Pro Git latest release asset. The Kleppmann book has no legitimate free source and is `local`.
- Pro Git's upstream asset is rebuilt over time, so its pinned sha256 is the local copy; a newer upstream build mismatches and `fetch` flags it (recorded in the manifest `note`). This is the honest behavior: the manifest pins a hash, and fetch tells the truth when upstream has moved.
- `fetch` sends a generic `User-Agent` and never the user's identity (the privacy rule).
- `corpus.json` is maintained by hand from here; the one-shot generator that bootstrapped it from the files on disk lived in the job scratch dir and is not committed.

---

## self-review checklist

- [x] Scope is one concept: reproducible corpora from a manifest. The `add`-grain change is deferred to 018 (hard rule 6).
- [x] `context_files` covers the design-doc step, the CLI pattern, the vocabulary (to confirm no tag), and the source-id Decisions.
- [x] Signal contract: emits nothing; vocabulary untouched. The no-signal choice is recorded as agent-resolved.
- [x] Artifact contract is gradable: the manifest shape, the `fetch_corpus` surface, the subparser, both pytest exit codes.
- [x] Observation contract present (`pass_kind: functional`): offline fetch-logic tests + the gated real fetch + the manifest-matches-disk check.
- [x] Sprint sweet spot: the manifest, one module, one CLI wire, one test — one cohesive feature.
