"""server.py -- the MCP stdio server.

Tools. `retrieve` searches packs and returns one text part per pack, each the
filled template. `open_page` reads one whole page of a document that `retrieve`
cited; a model may open `page_limit` pages for each question, and a new
`retrieve` starts the count again. With a limit of 0 the tool is not offered.
The descriptions list the built packs, because a model cannot name a pack it has
not been told of, and tool descriptions are what every client shows a model.

Prompts and resources. One of each per built pack. Choosing a pack's prompt makes
it active for the session: a `retrieve` that names no pack searches the active
ones. A pack's resource lists its documents. Pages are not resources, because that
would go round the limit.

stdout is the MCP protocol stream and nothing else writes to it. The signal
JSONL goes only to the `--signals-out` file; any log line goes to stderr.

Signals (vocabulary 0.7): SERVER_STARTED once before the stdio loop, a LISTED tag
per list request, TOOL_CALLED per call, followed by retrieve's own QUERY_RECEIVED
or by PAGE_OPENED / PAGE_REFUSED, SERVER_STOPPED once after the stream closes.

Run: `python -m sagerag.server --signals-out PATH` (or `sagerag serve`).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path
from urllib.parse import quote, unquote

from mcp import types
from mcp.server import Server
from mcp.server.lowlevel.helper_types import ReadResourceContents
from mcp.server.stdio import stdio_server

from sagerag.build import VOCAB_VERSION
from sagerag.pack import pack_dir
from sagerag.reading import PageError, documents, is_built, open_page
from sagerag.retrieval import retrieve
from sagerag.signals import dump_jsonl, new_emitter

REGISTRY_FILE = "registry.json"
TOOL_NAME = "retrieve"
OPEN_NAME = "open_page"
PAGE_LIMIT = 5  # pages a model may open per question: about 2,600 tokens, less than one full retrieve
RESOURCE_PREFIX = "sagerag://pack/"
DOCUMENTS_SHOWN = 12  # in a tool description, per pack

INSTRUCTIONS = (
    "SageRAG searches the user's own books and documents and returns their own words, cited by "
    "document and page. Use it to look things up in the source. Describe the problem in plain "
    "words; a question that already names the expected answer can only confirm it."
)


class ServerState:
    """What one server run knows: its settings, the active packs, and its counts."""

    def __init__(self, emit, registry_path=REGISTRY_FILE, embedder=None, trace_path=None,
                 reranker=None, rerank_min_score=None, compress_min_score=None, compressor=None,
                 template=None, max_sentences=None, top_m=8, page_limit=PAGE_LIMIT):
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
        self.page_limit = page_limit
        self.pages_opened = 0  # since the last question
        self.active: list[str] = []  # packs chosen through a prompt, this session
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

    def built_packs(self) -> dict[str, dict]:
        """name -> registry entry, for every pack that can be searched."""
        reg = self.registry()
        return {name: entry for name, entry in reg.items() if is_built(self.pack_dir(name, reg))}

    def built_pack_count(self) -> int:
        return len(self.built_packs())


def _about(state: ServerState, name: str, entry: dict) -> str:
    """One line on what a pack holds: its note, if any, and its documents."""
    titles = [d.title for d in documents(state.pack_dir(name, {name: entry}))]
    listed = "; ".join(titles[:DOCUMENTS_SHOWN])
    if len(titles) > DOCUMENTS_SHOWN:
        listed += f"; and {len(titles) - DOCUMENTS_SHOWN} more"
    note = entry.get("label")
    return f"{note}. Holds: {listed}" if note else f"Holds: {listed}"


def _names(state: ServerState) -> str:
    return ", ".join(state.built_packs()) or "none is built yet"


def handle_list_tools(state: ServerState) -> list[types.Tool]:
    packs = "\n".join(f"- {n}: {_about(state, n, e)}" for n, e in state.built_packs().items())
    follow = (f" For a short list of places to look, set `sentences` to 2, then read the best of them "
              f"with `{OPEN_NAME}`." if state.page_limit else "")
    tools = [types.Tool(
        name=TOOL_NAME,
        description=(
            "Search the user's own books and documents. Returns passages in the source's own words, "
            "each cited by document and page. Ask in plain words that describe the problem; do not "
            "name the answer you expect. The passages are ranked, but the right one is not always "
            f"first: read them and judge.{follow}\n\nPacks:\n{packs or '(none is built yet)'}"),
        inputSchema={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "the question or problem, in plain words"},
                "packs": {"type": "array", "items": {"type": "string"},
                          "description": "the packs to search, by the names listed above"},
                "top": {"type": "integer", "minimum": 1, "maximum": 30,
                        "description": f"passages to return from each pack (default {state.top_m})"},
                "sentences": {"type": "integer", "minimum": 1,
                              "description": "keep only this many of each passage's most relevant sentences "
                                             f"(default: {state.max_sentences or 'the whole passage'})"},
            },
            "required": ["query"],
        },
    )]
    if state.page_limit:
        tools.append(types.Tool(
            name=OPEN_NAME,
            description=(
                f"Read one whole page of a document that `{TOOL_NAME}` cited. Give the pack, and the document "
                "and page as the citation shows them: `[2] Refactoring.pdf p.119` is document "
                "\"Refactoring.pdf\", page 119; `essay.txt part 7` is page 7. To read on, ask for the next "
                f"page. You may open {state.page_limit} pages for each question; a new `{TOOL_NAME}` starts "
                "the count again."),
            inputSchema={
                "type": "object",
                "properties": {
                    "pack": {"type": "string"},
                    "document": {"type": "string", "description": "the document's file name, as cited"},
                    "page": {"type": "integer", "minimum": 1, "description": "the page or part number, as cited"},
                },
                "required": ["pack", "document", "page"],
            },
        ))
    return tools


def _text(text: str) -> types.TextContent:
    return types.TextContent(type="text", text=text)


def handle_call_tool(state: ServerState, name: str, arguments: dict | None) -> list[types.TextContent]:
    args = arguments or {}
    if name == TOOL_NAME:
        return _call_retrieve(state, args)
    if name == OPEN_NAME and state.page_limit:
        return _call_open(state, args)
    raise ValueError(f"unknown tool: {name!r}")


def _call_retrieve(state: ServerState, args: dict) -> list[types.TextContent]:
    packs = [str(p) for p in (args.get("packs") or state.active)]
    reg = state.registry()
    state.emit("TOOL_CALLED", tool_name=TOOL_NAME, packs=packs)
    state.retrieves_served += 1
    state.pages_opened = 0
    result = retrieve(
        [state.pack_dir(p, reg) for p in packs], args.get("query", ""), emit=state.emit,
        embedder=state.embedder, reranker=state.reranker, compressor=state.compressor,
        rerank_min_score=state.rerank_min_score,
        compress_min_score=state.compress_min_score, template=state.template,
        max_sentences=args.get("sentences") or state.max_sentences, top_m=args.get("top") or state.top_m,
        trace_path=state.trace_path,
    )
    # One content part per pack, not one joined string, so a client can place each
    # part where it belongs. A name that matched nothing is said, never dropped.
    parts = [_text(b) for b in result.blocks]
    built = state.built_packs()
    wrong = [p for p in packs if p not in built]
    if wrong:
        parts.append(_text(f"No pack is named {', '.join(map(repr, wrong))}. Packs: {_names(state)}"))
    elif not packs:
        parts.append(_text(f"No pack was named, so nothing was searched. Name one or more in `packs`: {_names(state)}"))
    elif not parts:
        parts.append(_text("The search failed: the question could not be embedded."))
    return parts


def _call_open(state: ServerState, args: dict) -> list[types.TextContent]:
    name, document, number = str(args.get("pack", "")), str(args.get("document", "")), args.get("page", 0)
    state.emit("TOOL_CALLED", tool_name=OPEN_NAME, packs=[name])
    try:
        if name not in state.built_packs():
            raise PageError("unknown_pack", f"No pack is named '{name}'. Packs: {_names(state)}", pack_name=name)
        if state.pages_opened >= state.page_limit:
            raise PageError(
                "limit", f"{state.pages_opened} pages opened for this question, and {state.page_limit} is the limit. "
                f"Answer from what you have read, or ask a new question with `{TOOL_NAME}`.",
                pack_name=name, rel_path=document, page=number)
        page = open_page(state.pack_dir(name, state.registry()), document, number)
    except PageError as exc:
        state.emit("PAGE_REFUSED", reason=exc.reason, **exc.where)
        return [_text(str(exc))]
    state.pages_opened += 1
    state.emit("PAGE_OPENED", pack_name=page.pack_name, rel_path=page.rel_path, page=page.number,
               opened=state.pages_opened, limit=state.page_limit)
    left = state.page_limit - state.pages_opened
    return [_text(f"{page.rel_path}, {page.unit} {page.number} of {page.last} "
                  f"({left} more may be opened for this question)\n\n{page.text}")]


def handle_list_resources(state: ServerState) -> list[types.Resource]:
    out = [types.Resource(uri=RESOURCE_PREFIX + quote(n), name=n, mimeType="application/json",
                          description=_about(state, n, e)) for n, e in state.built_packs().items()]
    state.emit("RESOURCE_LISTED", resource_count=len(out))
    return out


def handle_read_resource(state: ServerState, uri: str) -> str:
    built = state.built_packs()
    name = unquote(uri.removeprefix(RESOURCE_PREFIX)) if uri.startswith(RESOURCE_PREFIX) else ""
    if name not in built:
        raise ValueError(f"no such resource: {uri}. Packs: {_names(state)}")
    docs = documents(state.pack_dir(name, built))
    state.emit("RESOURCE_READ", uri=uri)
    return json.dumps({
        "pack": name, "note": built[name].get("label"),
        "documents": [{"document": d.rel_path, "title": d.title, f"{d.unit}s": d.last} for d in docs],
    }, indent=2, ensure_ascii=False)


def handle_list_prompts(state: ServerState) -> list[types.Prompt]:
    out = [types.Prompt(name=n, description=f"Look things up in this pack. {_about(state, n, e)}",
                        arguments=[types.PromptArgument(name="question", description="what to look up", required=False)])
           for n, e in state.built_packs().items()]
    state.emit("PROMPT_LISTED", prompt_count=len(out))
    return out


def handle_get_prompt(state: ServerState, name: str, arguments: dict | None) -> types.GetPromptResult:
    if name not in state.built_packs():
        raise ValueError(f"no such prompt: {name!r}. Packs: {_names(state)}")
    state.emit("PROMPT_ACTIVATED", prompt_name=name)
    if name not in state.active:
        state.active.append(name)
        state.emit("SESSION_PACKS_CHANGED", packs=list(state.active))
    read_on = f", and read the pages worth reading with `{OPEN_NAME}`" if state.page_limit else ""
    text = (f"Look this up in the SageRAG pack \"{name}\": search it with `{TOOL_NAME}`{read_on}. "
            "Cite the document and page.")
    question = ((arguments or {}).get("question") or "").strip()
    if question:
        text += f"\n\n{question}"
    return types.GetPromptResult(messages=[types.PromptMessage(role="user", content=_text(text))])


def build_server(state: ServerState) -> Server:
    server = Server("sagerag", instructions=INSTRUCTIONS)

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
        return [ReadResourceContents(handle_read_resource(state, str(uri)), "application/json")]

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
            state.emit("TOOLS_LISTED", tool_count=len(handle_list_tools(state)))
        return await inner(req)

    server.request_handlers[types.ListToolsRequest] = _listed

    return server


async def serve(signals_out: str | None = None, registry_path=REGISTRY_FILE, embedder=None,
                reranker=None, rerank_min_score=None, compress_min_score=None,
                template=None, max_sentences=None, top_m=8, page_limit=PAGE_LIMIT) -> None:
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
                        max_sentences=max_sentences, top_m=top_m, page_limit=page_limit)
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
