"""MCP stdio server (sprint 012): in-process handler tests plus a real stdio drive.

Deterministic tests build a StubEmbedder pack and call the handlers
that `build_server` registered on the low-level Server (looked up in
`server.request_handlers`), so the decorator wiring is exercised, not just the
helper functions. The integration test spawns `python -m sagerag.server` and
drives it with the SDK's ClientSession over stdio against a tiny real-Ollama pack.
"""
import asyncio
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

import pytest

from sagerag.inference.embedding import Embedder

pytest.importorskip("mcp")

from mcp import types  # noqa: E402
from support.small_packs import NOTES_FILES, QUERY, StubEmbedder, build_small_pack  # noqa: E402

from sagerag.inference.embedding import OllamaEmbedder  # noqa: E402
from sagerag.retrieval.search import SearchModels, SearchSettings  # noqa: E402
from sagerag.server.app import build_server  # noqa: E402
from sagerag.server.state import PAGE_LIMIT, ServerState  # noqa: E402
from sagerag.signals import assert_no_signal, assert_signal, new_emitter  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _register(tmp, name):
    (tmp / "registry.json").write_text(
        json.dumps({name: {"dir": str(tmp / f"src-{name}")}}), encoding="utf-8"
    )


def _server(tmp, reranker=None, rerank_min_score=None):
    em = new_emitter()
    state = ServerState(em.emit, tmp / "registry.json", SearchModels(StubEmbedder(), reranker),
                        SearchSettings(min_score=rerank_min_score))
    return em, state, build_server(state)


class StubReranker:
    """Scores 0.9 for a passage containing `key`, else 0.0. Deterministic, no torch.

    Gated to tests (injected, never shipped), the same env-gated-mock discipline
    as StubEmbedder (technique #48).
    """

    def __init__(self, key):
        self.key = key

    def __call__(self, query, passages):
        return [0.9 if self.key in p.lower() else 0.0 for p in passages]


def _call(server, name, arguments):
    req = types.CallToolRequest(
        method="tools/call", params=types.CallToolRequestParams(name=name, arguments=arguments)
    )
    return asyncio.run(server.request_handlers[types.CallToolRequest](req)).root


def _list(server):
    req = types.ListToolsRequest(method="tools/list")
    return asyncio.run(server.request_handlers[types.ListToolsRequest](req)).root


@pytest.fixture()
def kn(tmp_path):
    build_small_pack(tmp_path, "kn", NOTES_FILES, StubEmbedder())
    _register(tmp_path, "kn")
    return tmp_path


def test_the_tools_tell_a_model_which_packs_exist(kn):
    reg = json.loads((kn / "registry.json").read_text())
    reg["kn"]["label"] = "notes on storage"
    reg["ghost"] = {"dir": "y"}  # registered, not built
    (kn / "registry.json").write_text(json.dumps(reg))
    em, state, server = _server(kn)
    retrieve, opens = _list(server).tools
    assert (retrieve.name, opens.name) == ("retrieve", "open_page")
    assert "- kn: notes on storage. Holds: a; b; c; d" in retrieve.description
    assert "ghost" not in retrieve.description
    assert set(retrieve.inputSchema["properties"]) == {"query", "packs", "top", "sentences"}
    assert retrieve.inputSchema["required"] == ["query"]
    assert opens.inputSchema["required"] == ["pack", "document", "page"]
    assert f"Up to {PAGE_LIMIT} pages can be opened" in opens.description
    assert_signal(em, "TOOLS_LISTED", tool_count=2)


def test_a_call_may_ask_for_the_whole_passage(tmp_path):
    text = "Storage engines write pages. Cats sleep. Dogs bark.\n"
    build_small_pack(tmp_path, "p", {"a.md": text}, StubEmbedder())
    _register(tmp_path, "p")
    server = build_server(ServerState(new_emitter().emit, tmp_path / "registry.json",
                                      SearchModels(StubEmbedder(), StubReranker("Storage")), SearchSettings(sentences=1)))
    ask = {"query": QUERY, "packs": ["p"]}
    assert "Cats" not in _call(server, "retrieve", ask).content[0].text
    assert text.strip() in _call(server, "retrieve", {**ask, "sentences": 0}).content[0].text


def test_the_instructions_name_open_page_only_when_it_is_served(kn):
    def instructions(pages):
        state = ServerState(new_emitter().emit, kn / "registry.json", SearchModels(), SearchSettings(), pages)
        return build_server(state).instructions

    assert "`open_page`" in instructions(5) and "{levels}" not in instructions(5)
    assert "open_page" not in instructions(0) and "`retrieve`" in instructions(0)


def test_a_long_shelf_is_cut_short_in_the_description(kn, monkeypatch):
    import sagerag.server.state as server
    monkeypatch.setattr(server, "DOCUMENTS_SHOWN", 2)
    assert "Holds: a; b; and 2 more" in _list(_server(kn)[2]).tools[0].description


def test_the_help_gives_the_page_limit_the_server_keeps():
    from sagerag.cli.parser import HELP
    assert f"0 for none\n                             (default {PAGE_LIMIT})" in HELP


def test_pack_count_counts_built_packs(kn):
    _, state, _ = _server(kn)
    assert state.built_pack_count() == 1
    (kn / "registry.json").write_text(
        json.dumps({"kn": {"dir": "x"}, "ghost": {"dir": "y"}})
    )
    assert state.built_pack_count() == 1  # ghost has no pack.db


def test_call_retrieve_returns_the_filled_template_and_trace(kn):
    em, state, server = _server(kn)
    res = _call(server, "retrieve", {"query": QUERY, "packs": ["kn"]})
    assert not res.isError
    assert [part.type for part in res.content] == ["text", "text"]
    text = res.content[0].text
    assert res.content[1].text == "Full page: open_page(pack, document, page)"
    assert text.startswith("Commentary (pack: kn)\n")
    assert "[1] b.md > Beta\nbeta notes on storage engines and storage layout." in text
    tags = [s.tag for s in em.snapshot()]
    assert tags == [
        "TOOL_CALLED", "QUERY_RECEIVED", "QUERY_EMBEDDED", "DENSE_RANKED", "KEYWORD_RANKED",
        "RESULTS_FUSED", "CONTEXT_BLOCK_BUILT", "RETRIEVE_COMPLETE",
    ]
    called = assert_signal(em, "TOOL_CALLED", tool_name="retrieve", packs=["kn"])
    received = assert_signal(em, "QUERY_RECEIVED", packs=["kn"])
    assert called.payload["packs"] == received.payload["packs"]
    assert state.retrieves_served == 1
    assert (kn / "last_trace.json").is_file()


def test_call_retrieve_without_packs_names_the_packs(kn):
    em, state, server = _server(kn)
    res = _call(server, "retrieve", {"query": QUERY})
    assert not res.isError
    assert res.content[0].text == "No pack was named, so nothing was searched. Name one or more in `packs`: kn"
    assert [s.tag for s in em.snapshot()] == ["TOOL_CALLED", "QUERY_RECEIVED", "QUERY_UNANSWERED"]
    assert_signal(em, "TOOL_CALLED", tool_name="retrieve", packs=[])
    assert_signal(em, "QUERY_RECEIVED", packs=[])
    assert_no_signal(em, "RETRIEVE_COMPLETE")


def test_call_retrieve_with_unbuilt_pack_is_unanswered(kn):
    em, state, server = _server(kn)
    res = _call(server, "retrieve", {"query": QUERY, "packs": ["nope"]})
    assert res.content[0].text == "No pack is named 'nope'. Packs: kn"
    assert_signal(em, "TOOL_CALLED", packs=["nope"])
    assert_signal(em, "QUERY_RECEIVED", packs=["nope"])
    assert_signal(em, "QUERY_UNANSWERED")


class BoomEmbedder(Embedder):
    """Raises on every embed, like a backend that is down."""

    model = "boom"
    adapter = "stub"

    def __call__(self, texts):
        raise ConnectionError("embedding backend unreachable")

    def embed_query(self, text):
        raise ConnectionError("embedding backend unreachable")


def test_call_retrieve_survives_embed_failure(kn):
    # A query-embed failure is a clean, traced response, not a crash: the pack is
    # skipped with QUERY_EMBED_FAILED and the run still terminates.
    em = new_emitter()
    state = ServerState(em.emit, kn / "registry.json", SearchModels(BoomEmbedder()), SearchSettings())
    server = build_server(state)
    res = _call(server, "retrieve", {"query": QUERY, "packs": ["kn"]})
    assert not res.isError
    assert res.content and res.content[0].type == "text"
    assert_signal(em, "QUERY_EMBED_FAILED", pack_name="kn")
    tags = [s.tag for s in em.snapshot()]
    assert "RETRIEVE_COMPLETE" in tags or "QUERY_UNANSWERED" in tags


def test_retrieve_returns_one_part_per_pack(tmp_path):
    # Routed retrieval: each pack is its own content part, not one joined
    # string, so a client places each where it belongs.
    build_small_pack(tmp_path, "a", NOTES_FILES, StubEmbedder())
    build_small_pack(tmp_path, "b", NOTES_FILES, StubEmbedder())
    (tmp_path / "registry.json").write_text(json.dumps({
        "a": {"dir": str(tmp_path / "src-a")},
        "b": {"dir": str(tmp_path / "src-b")},
    }), encoding="utf-8")
    em = new_emitter()
    state = ServerState(em.emit, tmp_path / "registry.json", SearchModels(StubEmbedder()), SearchSettings())
    server = build_server(state)
    res = _call(server, "retrieve", {"query": QUERY, "packs": ["a", "b"]})
    assert not res.isError
    assert len(res.content) == 3  # the packs, and how to read a full page
    assert res.content[0].text.startswith("Commentary (pack: a)")
    assert res.content[1].text.startswith("Commentary (pack: b)")


def test_served_call_uses_the_user_template(kn):
    state = ServerState(new_emitter().emit, kn / "registry.json", SearchModels(StubEmbedder()),
                        SearchSettings(template="From {{pack}}:\n{{passages}}"))
    res = _call(build_server(state), "retrieve", {"query": QUERY, "packs": ["kn"]})
    assert res.content[0].text.startswith("From kn:\n[1] b.md > Beta\n")


def test_served_call_honors_top_and_sentences(kn):
    em = new_emitter()
    state = ServerState(em.emit, kn / "registry.json", SearchModels(StubEmbedder(), StubReranker("storage")),
                        SearchSettings(top=2, sentences=1))
    _call(build_server(state), "retrieve", {"query": QUERY, "packs": ["kn"]})
    assert_signal(em, "CONTEXT_BLOCK_BUILT", chunk_count=2)


def test_one_wrong_name_among_right_ones_is_said(kn):
    res = _call(_server(kn)[2], "retrieve", {"query": QUERY, "packs": ["kn", "typo"]})
    assert res.content[0].text.startswith("Commentary (pack: kn)")
    assert res.content[1].text == "No pack is named 'typo'. Packs: kn"


def test_a_call_may_set_top_and_sentences(kn):
    em, state, server = _server(kn, reranker=StubReranker("storage"))
    _call(server, "retrieve", {"query": QUERY, "packs": ["kn"], "top": 1, "sentences": 1})
    assert_signal(em, "CONTEXT_BLOCK_BUILT", chunk_count=1)
    assert _call(server, "retrieve", {"query": QUERY, "packs": ["kn"], "top": 0}).isError


# ---- opening pages ----

def _open(server, page=1, document="b.md", pack="kn"):
    return _call(server, "open_page", {"pack": pack, "document": document, "page": page})


def test_pages_open_up_to_the_limit_and_a_new_question_starts_again(kn):
    em = new_emitter()
    server = build_server(ServerState(em.emit, kn / "registry.json", SearchModels(StubEmbedder()),
                                      SearchSettings(), page_limit=2))
    _call(server, "retrieve", {"query": QUERY, "packs": ["kn"]})
    first = _open(server).content[0].text
    assert first.startswith("b.md, part 1 of 1 (1 more may be opened for this question)\n\n# Beta")
    assert "(0 more" in _open(server, document="a.md").content[0].text
    refused = _open(server, document="c.md")
    assert not refused.isError and "2 is the limit" in refused.content[0].text and "gamma" not in refused.content[0].text
    _call(server, "retrieve", {"query": QUERY, "packs": ["kn"]})
    assert "gamma notes" in _open(server, document="c.md").content[0].text
    opened = [(s.payload["opened"], s.payload["limit"]) for s in em.snapshot() if s.tag == "PAGE_OPENED"]
    assert opened == [(1, 2), (2, 2), (1, 2)]
    assert_signal(em, "PAGE_REFUSED", reason="limit", rel_path="c.md")


def test_a_page_that_cannot_be_opened_costs_nothing_and_says_what_can(kn):
    em, state, server = _server(kn)
    assert "a.md; b.md; c.md; d.md" in _open(server, document="zzz").content[0].text
    assert "b.md has parts 1 to 1" in _open(server, page=9).content[0].text
    assert "Packs: kn" in _open(server, pack="nope").content[0].text
    assert state.pages_opened == 0
    assert [s.payload["reason"] for s in em.snapshot() if s.tag == "PAGE_REFUSED"] == [
        "unknown_document", "unknown_page", "unknown_pack"]


def test_opening_can_be_turned_off(kn):
    em = new_emitter()
    server = build_server(ServerState(em.emit, kn / "registry.json", SearchModels(StubEmbedder()),
                                      SearchSettings(), page_limit=0))
    tools = _list(server).tools
    assert [t.name for t in tools] == ["retrieve"] and "open_page" not in tools[0].description
    assert _open(server).isError
    assert_no_signal(em, "PAGE_OPENED")


# ---- prompts and resources ----

def _ask(server, request):
    return asyncio.run(server.request_handlers[type(request)](request)).root


def test_each_pack_is_a_resource_that_lists_its_documents(kn):
    em, state, server = _server(kn)
    [res] = _ask(server, types.ListResourcesRequest(method="resources/list")).resources
    assert (res.name, str(res.uri)) == ("kn", "sagerag://pack/kn")
    read = types.ReadResourceRequest(method="resources/read", params=types.ReadResourceRequestParams(uri=res.uri))
    body = json.loads(_ask(server, read).contents[0].text)
    assert body["pack"] == "kn" and body["documents"][1] == {"document": "b.md", "title": "b", "parts": 1}
    assert_signal(em, "RESOURCE_LISTED", resource_count=1)
    assert_signal(em, "RESOURCE_READ", uri="sagerag://pack/kn")


def test_choosing_a_packs_prompt_makes_it_the_one_searched(kn):
    em, state, server = _server(kn)
    [prompt] = _ask(server, types.ListPromptsRequest(method="prompts/list")).prompts
    assert prompt.name == "kn" and [a.name for a in prompt.arguments] == ["question"]
    get = types.GetPromptRequest(method="prompts/get", params=types.GetPromptRequestParams(
        name="kn", arguments={"question": "how is storage laid out"}))
    text = _ask(server, get).messages[0].content.text
    assert '"kn"' in text and text.endswith("how is storage laid out")
    _ask(server, get)
    assert len([s for s in em.snapshot() if s.tag == "SESSION_PACKS_CHANGED"]) == 1  # only when it changed
    res = _call(server, "retrieve", {"query": QUERY})
    assert res.content[0].text.startswith("Commentary (pack: kn)")
    assert_signal(em, "TOOL_CALLED", packs=["kn"])


def test_packs_named_in_a_call_win_over_the_active_ones(kn):
    em, state, server = _server(kn)
    state.active = ["kn"]
    assert "No pack is named 'other'" in _call(server, "retrieve", {"query": QUERY, "packs": ["other"]}).content[0].text


def test_unknown_tool_is_an_error_and_emits_no_tool_called(kn):
    em, state, server = _server(kn)
    res = _call(server, "inspect", {"query": "x"})
    assert res.isError
    assert_no_signal(em, "TOOL_CALLED")


def test_server_module_emits_only_serve_tags():
    src = "".join(p.read_text(encoding="utf-8") for p in (PROJECT_ROOT / "sagerag" / "server").glob("*.py"))
    from sagerag.signals import load_vocabulary
    vocab = load_vocabulary()
    emitted = {t for t in vocab.tags() if re.search(rf"Tag\.{t}\b", src)}
    assert emitted == {t for t in vocab.tags() if vocab.category_of(t) == "serve"} | {"PAGE_OPENED", "PAGE_REFUSED"}
    assert "print(" not in src


def test_server_reranks_the_served_order(kn):
    em, state, server = _server(kn, reranker=StubReranker("indexing"), rerank_min_score=0.1)
    res = _call(server, "retrieve", {"query": QUERY, "packs": ["kn"]})
    text = res.content[0].text
    assert "[1] c.md > Gamma" in text
    assert "b.md > Beta" not in text


def test_server_refuses_only_when_a_floor_is_set(kn):
    em, state, server = _server(kn, reranker=StubReranker("sourdough"), rerank_min_score=0.1)
    res = _call(server, "retrieve", {"query": QUERY, "packs": ["kn"]})
    assert "(no relevant passage found in this pack)" in res.content[0].text
    assert_signal(em, "CONTEXT_BLOCK_BUILT", chunk_count=0)


def test_server_default_has_no_floor_and_does_not_refuse(kn):
    em, state, server = _server(kn, reranker=StubReranker("sourdough"))
    text = _call(server, "retrieve", {"query": QUERY, "packs": ["kn"]}).content[0].text
    assert "(no relevant passage found in this pack)" not in text
    assert text.startswith("Commentary (pack: kn)")


def test_server_without_reranker_keeps_fused_order(kn):
    em, state, server = _server(kn, reranker=None)
    res = _call(server, "retrieve", {"query": QUERY, "packs": ["kn"]})
    assert "[1] b.md > Beta" in res.content[0].text


# ---- real stdio drive (Phase 2 boundary) ----

REAL_MODEL = "embeddinggemma-2:latest"


def _ollama_has(model):
    try:
        with urllib.request.urlopen("http://localhost:11434/api/tags", timeout=2) as r:
            return model in {m["name"] for m in json.loads(r.read())["models"]}
    except Exception:
        return False


@pytest.mark.skipif(not _ollama_has(REAL_MODEL), reason=f"Ollama or {REAL_MODEL} not available")
def test_real_client_session_over_stdio_through_real_server(tmp_path):
    from mcp.client.session import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    files = {
        "ocean.md": "# Ocean\n\nTides rise and fall with the moon. Salt water covers most of the planet.\n",
        "baking.md": "# Baking\n\nSourdough needs a ripe starter, flour, water, and a long slow rise.\n",
        "orbits.md": "# Orbits\n\nThe quasarflux anomaly appears when a probe crosses the heliopause.\n",
        "gardens.md": "# Gardens\n\nTomatoes want full sun and steady watering through the summer.\n",
    }
    build_small_pack(tmp_path, "real", files, OllamaEmbedder(model=REAL_MODEL))
    _register(tmp_path, "real")
    sink = tmp_path / "signals.jsonl"
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "sagerag", "serve", "--pages", "1", "--signals-out", str(sink)],
        env={**os.environ, "PYTHONPATH": str(PROJECT_ROOT)},
        cwd=str(tmp_path),
    )

    async def drive():
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await asyncio.wait_for(session.initialize(), 60)
                tools = await asyncio.wait_for(session.list_tools(), 30)
                call = await asyncio.wait_for(
                    session.call_tool("retrieve", {"query": "quasarflux", "packs": ["real"]}), 120
                )
                page = {"pack": "real", "document": "orbits.md", "page": 1}
                opened = [await asyncio.wait_for(session.call_tool("open_page", page), 30) for _ in range(2)]
                resources = (await session.list_resources()).resources
                body = await session.read_resource(resources[0].uri)
                prompts = (await session.list_prompts()).prompts
                await session.get_prompt(prompts[0].name, {"question": "q"})
                again = await asyncio.wait_for(session.call_tool("retrieve", {"query": "quasarflux"}), 120)
                return tools, call, opened, body, again

    tools, call, opened, body, again = asyncio.run(drive())
    assert [t.name for t in tools.tools] == ["retrieve", "open_page"]
    assert "- real: Holds: baking; gardens; ocean; orbits" in tools.tools[0].description
    assert "heliopause" in opened[0].content[0].text and "1 is the limit" in opened[1].content[0].text
    assert json.loads(body.contents[0].text)["pack"] == "real"
    assert "quasarflux anomaly" in again.content[0].text  # the prompt made the pack active
    assert not call.isError
    text = call.content[0].text
    assert text.startswith("Commentary (pack: real)")
    assert "[1] orbits.md > Orbits" in text and "quasarflux anomaly" in text

    rows = [json.loads(line) for line in sink.read_text(encoding="utf-8").splitlines()]
    tags = [r["tag"] for r in rows]
    assert tags == [
        "SERVER_STARTED", "TOOLS_LISTED", "TOOL_CALLED", "QUERY_RECEIVED", "QUERY_EMBEDDED",
        "DENSE_RANKED", "KEYWORD_RANKED", "RESULTS_FUSED", "CONTEXT_BLOCK_BUILT",
        "RETRIEVE_COMPLETE", "TOOL_CALLED", "PAGE_OPENED", "TOOL_CALLED", "PAGE_REFUSED",
        "RESOURCE_LISTED", "RESOURCE_READ", "PROMPT_LISTED", "PROMPT_ACTIVATED", "SESSION_PACKS_CHANGED",
        "TOOL_CALLED", "QUERY_RECEIVED", "QUERY_EMBEDDED", "DENSE_RANKED", "KEYWORD_RANKED",
        "RESULTS_FUSED", "CONTEXT_BLOCK_BUILT", "RETRIEVE_COMPLETE", "SERVER_STOPPED",
    ]
    by_tag = {r["tag"]: r for r in rows}
    assert by_tag["SERVER_STARTED"]["pack_count"] == 1
    assert by_tag["TOOLS_LISTED"]["tool_count"] == 2
    assert by_tag["TOOL_CALLED"]["packs"] == by_tag["QUERY_RECEIVED"]["packs"] == ["real"]
    assert by_tag["SERVER_STOPPED"]["retrieves_served"] == 2
