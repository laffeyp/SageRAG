"""The MCP server, over stdio.

stdout is the protocol and nothing else writes to it. Signals go to the file given by
`--signals-out`, and log lines to stderr.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from pathlib import Path
from typing import Any

from mcp import types
from mcp.server import Server
from mcp.server.lowlevel.helper_types import ReadResourceContents
from mcp.server.stdio import stdio_server
from pydantic import AnyUrl

from sagerag.inference.pruning import Compressor, default_compressor
from sagerag.inference.reranking import Reranker, default_reranker
from sagerag.packs.registry import REGISTRY_FILE
from sagerag.packs.store import PAGE_LIMIT
from sagerag.retrieval.search import SearchModels, SearchSettings
from sagerag.server.resources import (
    handle_get_prompt,
    handle_list_prompts,
    handle_list_resources,
    handle_read_resource,
)
from sagerag.server.state import ServerState
from sagerag.server.tools import OPEN_PAGE_TOOL, RETRIEVE_TOOL, handle_call_tool, handle_list_tools
from sagerag.signals import VOCAB_VERSION, Tag, dump_jsonl, new_emitter

SERVER_NAME = "sagerag"
OPTION_SIGNALS_OUT = "--signals-out"
PROGRAM = "sagerag.server"
PATH_METAVAR = "PATH"
APPLICATION_JSON = "application/json"

INSTRUCTIONS = """\
SageRAG is the retrieval component of a RAG (retrieval-augmented generation) system. It supplies \
passages from a local collection of books and documents to the language model that calls it, with \
the document and page of each.

It is a standard hybrid retrieval pipeline. Documents are grouped into packs and divided along \
their headings into passages of up to about 700 tokens. Each passage is indexed twice: as a dense \
embedding, which matches by meaning, and in a BM25 keyword index, which matches by word in any of \
its forms. A query runs against both indexes, the two rankings are merged by reciprocal rank \
fusion, and a cross-encoder reranks the top 30.

{levels}

Every query returns the closest passages in the pack, so the relevance of the results depends on \
what the pack covers."""
TWO_LEVELS = (
    f"Retrieval has two levels. `{RETRIEVE_TOOL}` returns the highest-ranked passages, each cut to its "
    "best-matching sentences, as a ranked list of places in the documents. "
    f"`{OPEN_PAGE_TOOL}` returns the complete page for any of them. All text is verbatim from the source."
)
ONE_LEVEL = (
    f"`{RETRIEVE_TOOL}` returns the highest-ranked passages, each cut to its best-matching sentences. "
    "All text is verbatim from the source."
)


def build_server(state: ServerState) -> Server:
    levels = TWO_LEVELS if state.page_limit else ONE_LEVEL
    server = Server(SERVER_NAME, instructions=INSTRUCTIONS.format(levels=levels))

    @server.list_tools()  # type: ignore[no-untyped-call, untyped-decorator]  # `mcp` leaves it untyped
    async def _list_tools() -> list[types.Tool]:
        return handle_list_tools(state)

    @server.call_tool()  # type: ignore[untyped-decorator]  # `mcp` leaves it untyped
    async def _call_tool(name: str, arguments: dict[str, Any] | None) -> list[types.TextContent]:
        return handle_call_tool(state, name, arguments)

    @server.list_resources()  # type: ignore[no-untyped-call, untyped-decorator]  # `mcp` leaves it untyped
    async def _list_resources() -> list[types.Resource]:
        return handle_list_resources(state)

    @server.read_resource()  # type: ignore[no-untyped-call, untyped-decorator]  # `mcp` leaves it untyped
    async def _read_resource(uri: AnyUrl) -> list[ReadResourceContents]:
        return [ReadResourceContents(handle_read_resource(state, str(uri)), APPLICATION_JSON)]

    @server.list_prompts()  # type: ignore[no-untyped-call, untyped-decorator]  # `mcp` leaves it untyped
    async def _list_prompts() -> list[types.Prompt]:
        return handle_list_prompts(state)

    @server.get_prompt()  # type: ignore[no-untyped-call, untyped-decorator]  # `mcp` leaves it untyped
    async def _get_prompt(name: str, arguments: dict[str, str] | None) -> types.GetPromptResult:
        return handle_get_prompt(state, name, arguments)

    # The SDK re-invokes the list handler with req=None to refresh its tool cache
    # before validating a tools/call. TOOLS_LISTED marks a client's tools/list
    # only, so emit in a wrapper that skips that internal refresh.
    inner = server.request_handlers[types.ListToolsRequest]

    async def _listed(req: types.ListToolsRequest | None) -> types.ServerResult:
        if req is not None:
            state.emit(Tag.TOOLS_LISTED, tool_count=len(handle_list_tools(state)))
        return await inner(req)

    server.request_handlers[types.ListToolsRequest] = _listed

    return server


def _load_reranker() -> Reranker | None:
    try:
        return default_reranker()
    except Exception as exc:  # noqa: BLE001 - whatever stops the model loading, the server still serves
        sys.stderr.write(
            f"sagerag: reranker unavailable, serving the un-reranked order ({type(exc).__name__}: {exc})\n"
        )
        return None


def _load_pruner(settings: SearchSettings) -> Compressor | None:
    """The pruner, when the settings ask for one and it can be had."""
    if settings.compress is None:
        return None
    try:
        return default_compressor()
    except Exception as exc:  # noqa: BLE001 - whatever stops the model loading, the server still serves
        sys.stderr.write(
            "sagerag: compression unavailable, serving uncompressed; install "
            "'sagerag[compress]' and run 'python -m spacy download xx_sent_ud_sm' "
            f"({type(exc).__name__}: {exc})\n"
        )
        return None


async def serve(
    settings: SearchSettings = SearchSettings(),
    page_limit: int = PAGE_LIMIT,
    signals_out: str | None = None,
    registry_path: Path = Path(REGISTRY_FILE),
) -> None:
    em = new_emitter(max_buffer=500)  # long-lived process: bound the buffer
    models = SearchModels(reranker=_load_reranker(), pruner=_load_pruner(settings))
    state = ServerState(em.emit, registry_path, models, settings, page_limit)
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog=PROGRAM)
    parser.add_argument(OPTION_SIGNALS_OUT, metavar=PATH_METAVAR)
    args = parser.parse_args(argv)
    asyncio.run(serve(signals_out=args.signals_out))
    return 0
