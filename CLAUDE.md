# CLAUDE.md — SageRAG

This project runs under Signal-Driven Development — the method, in `sdd-kit-3/`. The file layout follows the document-organization guide, not the kit's example layout.

**Read `sdd-kit-3/AGENTS.md` in full at session start.** It is the load-bearing working agreement (the method). `BLACKBOARD.md` is at the root, as the kit says. Where the kit names `sprints/` and `KIT_DIARY.md`, this project's files are laid out differently; the map is below.

Then read, in order: `BLACKBOARD.md` (the decision log; `tail -n 60 BLACKBOARD.md` for the recent record, newest last), `WORKING_AGREEMENT.md`, `signals/0.7.json` (the live locked vocabulary), `process/planning/README.md` with the folders it marks open, and the current task cards under `process/tasks/`.

Layout:

- `BLACKBOARD.md` — the project's record and decisions (named `LOG.md` from 2026-12-10 to 2026-12-27); append-only, newest entry last.
- `LESSONS.md` — lessons about the method (was `KIT_DIARY.md`); newest last.
- `process/planning/<YYYY-MM-DD-subject>/` — a piece of work's plan, design, review, research; `superseded/` holds old rounds. `process/planning/README.md` is the index.
- `process/planning/2026-12-04-founding-spec/stylerag-spec-round-2.md` — the founding specification (round 1 in its `superseded/`).
- `process/tasks/sprint-NNN-slug.md` — the task cards (the sprints).
- `process/reports/` — what was measured: `README.md` is the table of findings, and each test has its `SPIKE-<date>-<subject>.md`. The scripts and raw results are in `eval/`.
- `signals/` — the locked signal vocabulary; the code reads it, so it stays here.
- `RUNBOOK-YYYY-MM-DD-project-rN.md` at the repository root — build, test, serve, recover.

The kit folder `sdd-kit-3/` is read-only (hard rule 1). No deletions (hard rule 12): restructures land in new files or round-N versions.
