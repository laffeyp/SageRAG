"""The two tools: `retrieve` searches packs, and `open_page` reads a page that was cited.

A client may open `page_limit` pages for each question, and a new `retrieve` starts the count
again. The descriptions list the packs, because a client cannot name one it has not been told
of, and tool descriptions are what every client shows.
"""

from __future__ import annotations

from mcp import types

from sagerag.exceptions import PageError, PageRefusal
from sagerag.packs.store import open_page
from sagerag.retrieval.search import retrieve
from sagerag.server.state import ServerState, _about, _names
from sagerag.signals import Tag

TEXT_CONTENT = "text"
QUERY_ARGUMENT = "query"
PAGE_ARGUMENT = "page"
PACK_ARGUMENT = "pack"
DOCUMENT_ARGUMENT = "document"
TYPE = "type"
PROPERTIES = "properties"
REQUIRED = "required"
OBJECT = "object"
PACKS_ARGUMENT = "packs"
SENTENCES_ARGUMENT = "sentences"
TOP_ARGUMENT = "top"
DESCRIPTION = "description"
STRING = "string"
ITEMS = "items"
ARRAY = "array"
MINIMUM = "minimum"
MAXIMUM = "maximum"
INTEGER = "integer"

RETRIEVE_TOOL = "retrieve"
OPEN_PAGE_TOOL = "open_page"


def handle_list_tools(state: ServerState) -> list[types.Tool]:
    packs = "\n".join(f"- {n}: {_about(state, n, e)}" for n, e in state.built_packs().items())
    follow = (
        f" For a short list of places to look, set `sentences` to 2, then read the best of them with `{OPEN_PAGE_TOOL}`."
        if state.page_limit
        else ""
    )
    tools = [
        types.Tool(
            name=RETRIEVE_TOOL,
            description=(
                "Search the user's own books and documents. Returns passages in the source's own words, "
                "each cited by document and page. Ask in plain words that describe the problem; do not "
                "name the answer you expect. The passages are ranked, but the right one is not always "
                f"first: read them and judge.{follow}\n\nPacks:\n{packs or '(none is built yet)'}"
            ),
            inputSchema={
                TYPE: OBJECT,
                PROPERTIES: {
                    QUERY_ARGUMENT: {TYPE: STRING, DESCRIPTION: "the question or problem, in plain words"},
                    PACKS_ARGUMENT: {
                        TYPE: ARRAY,
                        ITEMS: {TYPE: STRING},
                        DESCRIPTION: "the packs to search, by the names listed above",
                    },
                    TOP_ARGUMENT: {
                        TYPE: INTEGER,
                        MINIMUM: 1,
                        MAXIMUM: 30,
                        DESCRIPTION: f"passages to return from each pack (default {state.top_m})",
                    },
                    SENTENCES_ARGUMENT: {
                        TYPE: INTEGER,
                        MINIMUM: 1,
                        DESCRIPTION: "keep only this many of each passage's most relevant sentences "
                        f"(default: {state.max_sentences or 'the whole passage'})",
                    },
                },
                REQUIRED: [QUERY_ARGUMENT],
            },
        )
    ]
    if state.page_limit:
        tools.append(
            types.Tool(
                name=OPEN_PAGE_TOOL,
                description=(
                    f"Read one whole page of a document that `{RETRIEVE_TOOL}` cited. Give the pack, and the document "
                    "and page as the citation shows them: `[2] Refactoring.pdf p.119` is document "
                    '"Refactoring.pdf", page 119; `essay.txt part 7` is page 7. To read on, ask for the next '
                    f"page. You may open {state.page_limit} pages for each question; a new `{RETRIEVE_TOOL}` starts "
                    "the count again."
                ),
                inputSchema={
                    TYPE: OBJECT,
                    PROPERTIES: {
                        PACK_ARGUMENT: {TYPE: STRING},
                        DOCUMENT_ARGUMENT: {TYPE: STRING, DESCRIPTION: "the document's file name, as cited"},
                        PAGE_ARGUMENT: {TYPE: INTEGER, MINIMUM: 1, DESCRIPTION: "the page or part number, as cited"},
                    },
                    REQUIRED: [PACK_ARGUMENT, DOCUMENT_ARGUMENT, PAGE_ARGUMENT],
                },
            )
        )
    return tools


def _text(text: str) -> types.TextContent:
    return types.TextContent(type=TEXT_CONTENT, text=text)


def handle_call_tool(state: ServerState, name: str, arguments: dict | None) -> list[types.TextContent]:
    args = arguments or {}
    if name == RETRIEVE_TOOL:
        return _call_retrieve(state, args)
    if name == OPEN_PAGE_TOOL and state.page_limit:
        return _call_open(state, args)
    raise ValueError(f"unknown tool: {name!r}")


def _call_retrieve(state: ServerState, args: dict) -> list[types.TextContent]:
    packs = [str(p) for p in (args.get(PACKS_ARGUMENT) or state.active)]
    reg = state.registry()
    state.emit(Tag.TOOL_CALLED, tool_name=RETRIEVE_TOOL, packs=packs)
    state.retrieves_served += 1
    state.pages_opened = 0
    result = retrieve(
        [state.pack_dir(p, reg) for p in packs],
        args.get(QUERY_ARGUMENT, ""),
        emit=state.emit,
        embedder=state.embedder,
        reranker=state.reranker,
        compressor=state.compressor,
        rerank_min_score=state.rerank_min_score,
        compress_min_score=state.compress_min_score,
        template=state.template,
        max_sentences=args.get(SENTENCES_ARGUMENT) or state.max_sentences,
        top_m=args.get(TOP_ARGUMENT) or state.top_m,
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
    name, document, number = (
        str(args.get(PACK_ARGUMENT, "")),
        str(args.get(DOCUMENT_ARGUMENT, "")),
        args.get(PAGE_ARGUMENT, 0),
    )
    state.emit(Tag.TOOL_CALLED, tool_name=OPEN_PAGE_TOOL, packs=[name])
    try:
        if name not in state.built_packs():
            raise PageError(
                PageRefusal.UNKNOWN_PACK, f"No pack is named '{name}'. Packs: {_names(state)}", pack_name=name
            )
        if state.pages_opened >= state.page_limit:
            raise PageError(
                PageRefusal.LIMIT,
                f"{state.pages_opened} pages opened for this question, and {state.page_limit} is the limit. "
                f"Answer from what you have read, or ask a new question with `{RETRIEVE_TOOL}`.",
                pack_name=name,
                rel_path=document,
                page=number,
            )
        page = open_page(state.pack_dir(name, state.registry()), document, number)
    except PageError as exc:
        state.emit(Tag.PAGE_REFUSED, reason=exc.reason, **exc.where)
        return [_text(str(exc))]
    state.pages_opened += 1
    state.emit(
        Tag.PAGE_OPENED,
        pack_name=page.pack_name,
        rel_path=page.rel_path,
        page=page.number,
        opened=state.pages_opened,
        limit=state.page_limit,
    )
    left = state.page_limit - state.pages_opened
    return [
        _text(
            f"{page.rel_path}, {page.unit} {page.number} of {page.last} "
            f"({left} more may be opened for this question)\n\n{page.text}"
        )
    ]
