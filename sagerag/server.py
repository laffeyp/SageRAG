"""server.py -- the MCP stdio server (spec section 7, v1 scope).

One tool, `retrieve`. `tools/list` returns it; `tools/call` resolves the named
packs to directories through `registry.json`, runs `sagerag.retrieval.retrieve`,
and returns one text part per pack, each the filled template. No prompts, no session
state, no resources: the client names packs in the call's `packs` argument.

stdout is the MCP protocol stream and nothing else writes to it. The signal
JSONL goes only to the `--signals-out` file; any log line goes to stderr.

Signals (vocabulary 0.6): SERVER_STARTED once before the stdio loop,
TOOLS_LISTED per tools/list, TOOL_CALLED per tools/call of `retrieve` (followed
by retrieve's own QUERY_RECEIVED with the same packs), SERVER_STOPPED once
after the stream closes. The retrieve_run tags come from retrieval.py.

Run: `python -m sagerag.server --signals-out PATH` (or `sagerag serve`).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

from mcp import types
from mcp.server import Server
from mcp.server.stdio import stdio_server

from sagerag.build import VOCAB_VERSION
from sagerag.pack import pack_dir
from sagerag.retrieval import retrieve
from sagerag.signals import dump_jsonl, new_emitter

REGISTRY_FILE = "registry.json"
TOOL_NAME = "retrieve"
NO_PACK_TEXT = (
    "No pack is active: name at least one built pack in the `packs` argument "
    "of the retrieve call."
)
RETRIEVE_TOOL = types.Tool(
    name=TOOL_NAME,
    description="Retrieve context from SageRAG packs for the current task.",
    inputSchema={
        "type": "object",
        "properties": {
            "query": {"type": "string"},
            "packs": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["query"],
    },
)


class ServerState:
    """Emitter, registry location, and the retrieve counter for one server run."""

    def __init__(self, emit, registry_path=REGISTRY_FILE, embedder=None, trace_path=None,
                 reranker=None, rerank_min_score=None, compress_min_score=None, compressor=None,
                 template=None, max_sentences=None, top_m=8):
        self.emit = emit
        self.registry_path = Path(registry_path)
        self.embedder = embedder
        self.reranker = reranker
        self.rerank_min_score = rerank_min_score
        self.compress_min_score = compress_min_score
        self.compressor = compressor
        self.template = template
        self.max_sentences = max_sentences
        self.top_m = top_m
        root = self.registry_path.resolve().parent
        self.packs_root = root / "packs"
        self.trace_path = Path(trace_path) if trace_path else root / "last_trace.json"
        self.retrieves_served = 0

    def registry(self) -> dict:
        if not self.registry_path.is_file():
            return {}
        return json.loads(self.registry_path.read_text(encoding="utf-8"))

    def pack_dir(self, name: str, registry: dict) -> Path:
        if name not in registry:
            return self.packs_root / name  # unregistered: retrieve reports it as unanswered
        return pack_dir(self.packs_root, name)

    def built_pack_count(self) -> int:
        reg = self.registry()
        return sum(
            1 for name in reg
            if (self.pack_dir(name, reg) / "pack.db").is_file()
            and (self.pack_dir(name, reg) / "pack.json").is_file()
        )


def handle_list_tools(state: ServerState) -> list[types.Tool]:
    return [RETRIEVE_TOOL]


def handle_call_tool(state: ServerState, name: str, arguments: dict | None) -> list[types.TextContent]:
    if name != TOOL_NAME:
        raise ValueError(f"unknown tool: {name!r}")
    args = arguments or {}
    query = args.get("query", "")
    packs = [str(p) for p in (args.get("packs") or [])]
    reg = state.registry()
    state.emit("TOOL_CALLED", tool_name=TOOL_NAME, packs=packs)
    state.retrieves_served += 1
    result = retrieve(
        [state.pack_dir(p, reg) for p in packs], query, emit=state.emit,
        embedder=state.embedder, reranker=state.reranker, compressor=state.compressor,
        rerank_min_score=state.rerank_min_score,
        compress_min_score=state.compress_min_score, template=state.template,
        max_sentences=state.max_sentences, top_m=state.top_m,
        trace_path=state.trace_path,
    )
    # One content part per pack, not one joined string, so a client can place
    # each part where it belongs. Empty result keeps the single no-pack reply.
    if result.blocks:
        return [types.TextContent(type="text", text=b) for b in result.blocks]
    return [types.TextContent(type="text", text=NO_PACK_TEXT)]


def build_server(state: ServerState) -> Server:
    server = Server("sagerag")

    @server.list_tools()
    async def _list_tools() -> list[types.Tool]:
        return handle_list_tools(state)

    @server.call_tool()
    async def _call_tool(name: str, arguments: dict | None) -> list[types.TextContent]:
        return handle_call_tool(state, name, arguments)

    # The SDK re-invokes the list handler with req=None to refresh its tool cache
    # before validating a tools/call. TOOLS_LISTED marks a client's tools/list
    # only, so emit in a wrapper that skips that internal refresh.
    inner = server.request_handlers[types.ListToolsRequest]

    async def _listed(req):
        if req is not None:
            state.emit("TOOLS_LISTED", tool_count=len(handle_list_tools(state)))
        return await inner(req)

    server.request_handlers[types.ListToolsRequest] = _listed

    return server


async def serve(signals_out: str | None = None, registry_path=REGISTRY_FILE, embedder=None,
                reranker=None, rerank_min_score=None, compress_min_score=None,
                template=None, max_sentences=None, top_m=8) -> None:
    em = new_emitter(max_buffer=500)  # long-lived process: bound the buffer
    if reranker is None:
        try:
            from sagerag.reranking import default_reranker
            reranker = default_reranker()
        except Exception as exc:
            sys.stderr.write(
                "sagerag: reranker unavailable, serving the un-reranked order "
                f"({type(exc).__name__}: {exc})\n"
            )
    compressor = None
    if compress_min_score is not None:
        try:
            from sagerag.compression import default_compressor
            compressor = default_compressor()
        except Exception as exc:
            sys.stderr.write(
                "sagerag: compression unavailable, serving uncompressed; install "
                "'sagerag[compress]' and run 'python -m spacy download xx_sent_ud_sm' "
                f"({type(exc).__name__}: {exc})\n"
            )
    state = ServerState(em.emit, registry_path, embedder, reranker=reranker,
                        rerank_min_score=rerank_min_score, compress_min_score=compress_min_score,
                        compressor=compressor, template=template,
                        max_sentences=max_sentences, top_m=top_m)
    server = build_server(state)
    started = time.monotonic()
    em.emit("SERVER_STARTED", vocab_version=VOCAB_VERSION, pack_count=state.built_pack_count())
    try:
        async with stdio_server() as (read, write):
            await server.run(read, write, server.create_initialization_options())
    finally:
        em.emit(
            "SERVER_STOPPED", elapsed_seconds=round(time.monotonic() - started, 4),
            retrieves_served=state.retrieves_served,
        )
        if signals_out:
            dump_jsonl(em, signals_out)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="sagerag.server")
    parser.add_argument("--signals-out", metavar="PATH")
    args = parser.parse_args(argv)
    asyncio.run(serve(args.signals_out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
