"""The MCP server, over stdio.

stdout is the protocol and nothing else writes to it. Signals go to the file given by
`--signals-out`, and log lines to stderr.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time

from mcp import types
from mcp.server import Server
from mcp.server.lowlevel.helper_types import ReadResourceContents
from mcp.server.stdio import stdio_server

from sagerag.packs.registry import REGISTRY_FILE, TOP
from sagerag.server.resources import (
    handle_get_prompt,
    handle_list_prompts,
    handle_list_resources,
    handle_read_resource,
)
from sagerag.server.state import PAGE_LIMIT, ServerState
from sagerag.server.tools import handle_call_tool, handle_list_tools
from sagerag.signals import VOCAB_VERSION, Tag, dump_jsonl, new_emitter

SERVER_NAME = "sagerag"
OPTION_SIGNALS_OUT = "--signals-out"
PROGRAM = "sagerag.server"
PATH_METAVAR = "PATH"
APPLICATION_JSON = "application/json"

INSTRUCTIONS = (
    "SageRAG searches the user's own books and documents and returns their own words, cited by "
    "document and page. Use it to look things up in the source. Describe the problem in plain "
    "words; a question that already names the expected answer can only confirm it."
)


def build_server(state: ServerState) -> Server:
    server = Server(SERVER_NAME, instructions=INSTRUCTIONS)

    @server.list_tools()
    async def _list_tools() -> list[types.Tool]:
        return handle_list_tools(state)

    @server.call_tool()
    async def _call_tool(name: str, arguments: dict | None) -> list[types.TextContent]:
        return handle_call_tool(state, name, arguments)

    @server.list_resources()
    async def _list_resources() -> list[types.Resource]:
        return handle_list_resources(state)

    @server.read_resource()
    async def _read_resource(uri) -> list[ReadResourceContents]:
        return [ReadResourceContents(handle_read_resource(state, str(uri)), APPLICATION_JSON)]

    @server.list_prompts()
    async def _list_prompts() -> list[types.Prompt]:
        return handle_list_prompts(state)

    @server.get_prompt()
    async def _get_prompt(name: str, arguments: dict | None) -> types.GetPromptResult:
        return handle_get_prompt(state, name, arguments)

    # The SDK re-invokes the list handler with req=None to refresh its tool cache
    # before validating a tools/call. TOOLS_LISTED marks a client's tools/list
    # only, so emit in a wrapper that skips that internal refresh.
    inner = server.request_handlers[types.ListToolsRequest]

    async def _listed(req):
        if req is not None:
            state.emit(Tag.TOOLS_LISTED, tool_count=len(handle_list_tools(state)))
        return await inner(req)

    server.request_handlers[types.ListToolsRequest] = _listed

    return server


async def serve(
    signals_out: str | None = None,
    registry_path=REGISTRY_FILE,
    embedder=None,
    reranker=None,
    rerank_min_score=None,
    compress_min_score=None,
    template=None,
    max_sentences=None,
    top_m=TOP,
    page_limit=PAGE_LIMIT,
) -> None:
    em = new_emitter(max_buffer=500)  # long-lived process: bound the buffer
    if reranker is None:
        try:
            from sagerag.inference.reranking import default_reranker

            reranker = default_reranker()
        except Exception as exc:
            sys.stderr.write(
                f"sagerag: reranker unavailable, serving the un-reranked order ({type(exc).__name__}: {exc})\n"
            )
    compressor = None
    if compress_min_score is not None:
        try:
            from sagerag.inference.pruning import default_compressor

            compressor = default_compressor()
        except Exception as exc:
            sys.stderr.write(
                "sagerag: compression unavailable, serving uncompressed; install "
                "'sagerag[compress]' and run 'python -m spacy download xx_sent_ud_sm' "
                f"({type(exc).__name__}: {exc})\n"
            )
    state = ServerState(
        em.emit,
        registry_path,
        embedder,
        reranker=reranker,
        rerank_min_score=rerank_min_score,
        compress_min_score=compress_min_score,
        compressor=compressor,
        template=template,
        max_sentences=max_sentences,
        top_m=top_m,
        page_limit=page_limit,
    )
    server = build_server(state)
    started = time.monotonic()
    em.emit(Tag.SERVER_STARTED, vocab_version=VOCAB_VERSION, pack_count=state.built_pack_count())
    try:
        async with stdio_server() as (read, write):
            await server.run(read, write, server.create_initialization_options())
    finally:
        em.emit(
            Tag.SERVER_STOPPED,
            elapsed_seconds=round(time.monotonic() - started, 4),
            retrieves_served=state.retrieves_served,
        )
        if signals_out:
            dump_jsonl(em, signals_out)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog=PROGRAM)
    parser.add_argument(OPTION_SIGNALS_OUT, metavar=PATH_METAVAR)
    args = parser.parse_args(argv)
    asyncio.run(serve(args.signals_out))
    return 0
