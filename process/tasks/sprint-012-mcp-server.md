# Sprint 012 — MCP stdio server: expose `retrieve` to any tool-using client

---

```yaml
---
id: 012
status: closed
phase: 2
pass_kind: functional
---
```

---

## scope

Expose sprint 011's `retrieve` over a Model Context Protocol stdio server (spec §7), so any tool-using MCP client — the local `claude` CLI, a tool-using model on Ollama, a local codex, Claude Code — can call it. The server answers `tools/list` (one tool, `retrieve`, with the spec §7 input schema) and `tools/call` (`retrieve` runs §5 and returns the assembled context block as text). It resolves the pack names in the call to pack directories through `registry.json`, then calls `retrieve`. It emits the serve trace: `SERVER_STARTED`, `TOOLS_LISTED`, `TOOL_CALLED`, the nested retrieve trace, and `SERVER_STOPPED`.

This is the Phase 2 end-to-end boundary: the observation drives the real stdio server with a real MCP client (the `mcp` SDK's `ClientSession`), not a mock. v1 scope only: no `knowledge`/`style` prompts, no in-server session state, no resource surface — the client names packs in the `retrieve` call's `packs` argument (spec §8; the prompt/resource tags stay open proposals). Done when a client spawns the server over stdio, `tools/list` returns `retrieve`, a `tools/call` with a query and a built pack returns a `KNOWLEDGE_CONTEXT` block holding the matching chunk, and the JSONL signal sink shows `SERVER_STARTED → TOOLS_LISTED → TOOL_CALLED → QUERY_RECEIVED → … → RETRIEVE_COMPLETE → SERVER_STOPPED`.

---

## prerequisites

- Sprints 0, 001–011; vocabulary v0.4 locked (`signals/0.4.json`). The `serve` tags are already in the vocabulary (carried from v0.1); this sprint emits them and declares no new tag.
- `mcp` 1.30.0 is installed in the venv, pinned `<2` (see the 2026-12-05 sprint-012 Decision). Use the 1.x low-level API.

---

## context_files

- `sdd-kit-3/AGENTS.md` (read in full).
- `stylerag-spec.md` §7 (the stdio server; `tools/list`/`tools/call`; the `retrieve` input schema; the empty-block-when-no-pack rule) — read lines 180 to 207. §5 (what `retrieve` returns) for the block shape.
- `stylerag-spec-round-2.md` §7 (unchanged from round 1 for `tools`/`tools-call`; the resource surface is follow-on, not this sprint).
- `signals/0.4.json` — the `serve` tags and framing: `SERVER_STARTED(vocab_version, pack_count)`, `TOOLS_LISTED(tool_count)`, `TOOL_CALLED(tool_name, packs)`, `SERVER_STOPPED(elapsed_seconds, retrieves_served)`; the `server_session` stratum (frames `TOOLS_LISTED`/`TOOL_CALLED`, contains `retrieve_run`); the `state_transitions` rule `TOOL_CALLED → QUERY_RECEIVED` (same packs, when `tool_name == retrieve`).
- `stylerag/retrieval.py` (the `retrieve` function and `RetrieveResult`), `stylerag/blocks.py`, `stylerag/cli.py` (`registry.json` read, the `add`/`build` subcommands, the `<adapter>:<model>` embedder factory, `--signals-out`), `stylerag/signals.py` (the emitter; `new_emitter`, `dump_jsonl`).
- `WORKING_AGREEMENT.md` — the `.venv` interpreter; the JSONL-sink convention; the canonical-home registry (register `server.py`). Add an `mcp` bridge note.
- `BLACKBOARD.md ## Decisions` — the v1 scope (no prompts/session/resources; client names packs), the JSONL signal-sink decision (the out-of-process witness the stdio test reads), the `mcp<2` pin, the provider-neutral embedder.

The builder may read more of the kit but need not.

---

## signal contract

### Emits (all already in v0.4 — no new tags)

- `SERVER_STARTED(vocab_version, pack_count)` once, when the server initializes; `pack_count` is the number of built packs in `registry.json`.
- `TOOLS_LISTED(tool_count)` on a `tools/list` (tool_count is 1).
- `TOOL_CALLED(tool_name, packs)` on a `tools/call`; for `tool_name="retrieve"` it carries the `packs` named in the call and opens the nested `retrieve_run` (the `retrieve` function's own tags follow).
- `SERVER_STOPPED(elapsed_seconds, retrieves_served)` once, when the stdio stream closes.

### Invariants

- `SERVER_STARTED` is first and `SERVER_STOPPED` is last in the `server_session`; each fires once.
- A `retrieve` `TOOL_CALLED` is immediately followed by `QUERY_RECEIVED` with the same `packs` (the `state_transitions` rule).
- The server writes nothing to stdout except the MCP protocol stream; the signal JSONL goes to the `--signals-out` file (never stdout, which would corrupt the protocol).
- The vocabulary is not modified. `signals/0.1.json`…`0.4.json` unchanged.

---

## artifact contract

### Files added

- `stylerag/server.py`:
  - Builds a 1.x low-level `mcp.server.Server("stylerag")`.
  - `@server.list_tools()` returns one `mcp.types.Tool` named `retrieve` with description and the spec §7 `inputSchema` (`query: string` required, `packs: array[string]` optional). Emits `TOOLS_LISTED(tool_count=1)`.
  - `@server.call_tool()` for `retrieve`: resolve `packs` (the call's argument; if omitted, no pack is active in v1) to directories via `registry.json`; emit `TOOL_CALLED(tool_name="retrieve", packs=…)`; call `retrieve(pack_dirs, query, emit=…, …)`; return `[mcp.types.TextContent(type="text", text=<joined blocks>)]`. When no pack is named or built, return one `TextContent` whose text states no pack is active (the `retrieve` function emits `QUERY_UNANSWERED`).
  - An async `main()`/`serve(...)` that runs the server over `mcp.server.stdio.stdio_server()` with `server.create_initialization_options()`, emitting `SERVER_STARTED` before the loop and `SERVER_STOPPED` after it closes.
  - Takes a `--signals-out PATH` (JSONL sink, side-effect only) so the trace is capturable out-of-process; the emitter is wired to it.
- `tests/test_server.py`:
  - Deterministic (no network, no subprocess): build a knowledge pack with `StubEmbedder`, then call the registered `list_tools` and `call_tool` handlers in-process with a stub-embedder retrieve, asserting `TOOLS_LISTED`, `TOOL_CALLED(packs=…)`, the nested retrieve tags, and that the returned `TextContent` holds the `KNOWLEDGE_CONTEXT` block with the matching chunk.
  - Integration (skip if `mcp` or Ollama absent): spawn `python -m stylerag.server --signals-out <tmp>` as a subprocess over stdio via `mcp.client.stdio.stdio_client` + `mcp.client.session.ClientSession`; assert `tools/list` returns `retrieve`; call `retrieve` with a query and a built real-Ollama pack and assert the returned text holds the known-term chunk; then read the JSONL sink and assert the order `SERVER_STARTED → TOOLS_LISTED → TOOL_CALLED → QUERY_RECEIVED → … → RETRIEVE_COMPLETE → SERVER_STOPPED`.

### Files modified

- `stylerag/cli.py` — add a `serve` subcommand (or document `python -m stylerag.server`) that starts the server, passing `--signals-out` through.
- `WORKING_AGREEMENT.md` — register `server.py`'s canonical home; add an `mcp` bridge note (version 1.30.0, pinned `<2`; the low-level `Server` + `stdio_server`; stdout is the protocol, signals go to the sink).

### Content assertions

- `server.py` registers exactly one tool, `retrieve`, with the spec §7 schema.
- `server.py` emits `SERVER_STARTED`, `TOOLS_LISTED`, `TOOL_CALLED`, `SERVER_STOPPED`; the retrieve tags come from `retrieval.py`, not re-emitted here.
- No new tag in any `signals/*.json` (the file set and the 33-tag count unchanged).

### Command exit codes

- `.venv/bin/python -m pytest tests/test_server.py -v` returns 0 (the stdio integration test skips if `mcp`/Ollama absent).
- `.venv/bin/python -m pytest -k "not kleppmann and not real_ollama and not through_real"` returns 0.

---

## observation contract

### Deterministic (always runs; stub embedder, in-process)

- Over a `StubEmbedder` knowledge pack, the `list_tools` handler returns the `retrieve` tool and emits `TOOLS_LISTED(tool_count=1)`; the `call_tool` handler for a query emits `TOOL_CALLED(tool_name="retrieve", packs=[…])` then the retrieve_run tags, and returns a `TextContent` whose text is the `KNOWLEDGE_CONTEXT` block containing the expected chunk. A call with no pack returns a `TextContent` naming that no pack is active and the trace shows `QUERY_UNANSWERED`.

### Integration (skip if `mcp`/Ollama absent) — the Phase 2 boundary

- A real `ClientSession` drives the server as a subprocess over stdio. `tools/list` returns `retrieve`. A `tools/call` of `retrieve` with a query and a real-Ollama built pack returns text holding the known-term chunk. The JSONL sink, read after the client closes, shows `SERVER_STARTED → TOOLS_LISTED → TOOL_CALLED → QUERY_RECEIVED → QUERY_EMBEDDED → DENSE_RANKED → KEYWORD_RANKED → RESULTS_FUSED → CONTEXT_BLOCK_BUILT → RETRIEVE_COMPLETE → SERVER_STOPPED`, with the `TOOL_CALLED.packs` equal to the `QUERY_RECEIVED.packs`.

---

## done criteria

A real MCP client spawns the server over stdio, lists the `retrieve` tool, and calls it to get a context block holding the matching chunk; the serve-plus-retrieve trace in the JSONL sink is in the spec §7/§5 order with the terminals right. No new vocabulary. The suite passes.

---

## notes

- stdout is the MCP protocol stream. Any stray `print` to stdout corrupts it — the signal JSONL goes only to the `--signals-out` file; if the server logs, it logs to stderr.
- v1 names packs in the call. Do not add the `knowledge`/`style` prompts, `prompts/list`/`prompts/get`, session state, or `resources/list`/`resources/read` — those are open proposals (`PROMPT_LISTED`, `PROMPT_ACTIVATED`, `SESSION_PACKS_CHANGED`, `RESOURCE_LISTED`, `RESOURCE_READ`) for a follow-on sprint, not this one.
- Do not build the `page` column, `stylerag inspect last`, `stylerag packs`, or the style-profile generator here.
- Use the 1.x low-level `Server` decorators, not `FastMCP`/`MCPServer`. Keep the async surface small; the server is I/O, not compute.

---

## self-review checklist

- [x] Scope is one concept: a stdio MCP server exposing `retrieve` via `tools/list`/`tools/call`.
- [x] `context_files` covers spec §7, the v0.4 serve tags and framing, `retrieval.py`, the registry, and the `mcp` pin.
- [x] Signal contract uses only existing v0.4 tags; the `server_session` order and the `TOOL_CALLED → QUERY_RECEIVED` wiring are stated.
- [x] Artifact contract is gradable: one `retrieve` tool with the §7 schema, the four serve emits, the no-new-tag check, both pytest exit codes.
- [x] Observation contract: a real `ClientSession` drives the real stdio server (the Phase 2 boundary); the JSONL sink shows the full serve+retrieve order; the no-pack path returns an empty block.
- [x] v1 scope held: no prompts, no session state, no resources — recorded as open proposals.
- [x] Sprint sweet spot: `server.py` + the `cli.py` `serve` hook (+ a test and the bridge note); one concept.
