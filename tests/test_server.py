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
import sys
import urllib.request
from pathlib import Path

import pytest

pytest.importorskip("mcp")

from mcp import types  # noqa: E402

from sagerag.embedding import OllamaEmbedder  # noqa: E402
from sagerag.server import NO_PACK_TEXT, ServerState, build_server  # noqa: E402
from sagerag.signals import assert_no_signal, assert_signal, new_emitter  # noqa: E402
from test_retrieval import NOTES_FILES, QUERY, StubEmbedder, _build  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _register(tmp, name):
    (tmp / "registry.json").write_text(
        json.dumps({name: {"dir": str(tmp / f"src-{name}")}}), encoding="utf-8"
    )


def _server(tmp, reranker=None, rerank_min_score=None):
    em = new_emitter()
    state = ServerState(em.emit, tmp / "registry.json", embedder=StubEmbedder(),
                        reranker=reranker, rerank_min_score=rerank_min_score)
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
    _build(tmp_path, "kn", NOTES_FILES, StubEmbedder())
    _register(tmp_path, "kn")
    return tmp_path


def test_list_tools_returns_one_retrieve_tool_with_spec_schema(kn):
    em, state, server = _server(kn)
    res = _list(server)
    assert [t.name for t in res.tools] == ["retrieve"]
    tool = res.tools[0]
    assert tool.description == "Retrieve context from SageRAG packs for the current task."
    assert tool.inputSchema == {
        "type": "object",
        "properties": {
            "query": {"type": "string"},
            "packs": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["query"],
    }
    assert_signal(em, "TOOLS_LISTED", tool_count=1)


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
    assert len(res.content) == 1 and res.content[0].type == "text"
    text = res.content[0].text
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


def test_call_retrieve_without_packs_says_no_pack_active(kn):
    em, state, server = _server(kn)
    res = _call(server, "retrieve", {"query": QUERY})
    assert not res.isError
    assert res.content[0].text == NO_PACK_TEXT
    assert [s.tag for s in em.snapshot()] == ["TOOL_CALLED", "QUERY_RECEIVED", "QUERY_UNANSWERED"]
    assert_signal(em, "TOOL_CALLED", tool_name="retrieve", packs=[])
    assert_signal(em, "QUERY_RECEIVED", packs=[])
    assert_no_signal(em, "RETRIEVE_COMPLETE")


def test_call_retrieve_with_unbuilt_pack_is_unanswered(kn):
    em, state, server = _server(kn)
    res = _call(server, "retrieve", {"query": QUERY, "packs": ["nope"]})
    assert res.content[0].text == NO_PACK_TEXT
    assert_signal(em, "TOOL_CALLED", packs=["nope"])
    assert_signal(em, "QUERY_RECEIVED", packs=["nope"])
    assert_signal(em, "QUERY_UNANSWERED")


class BoomEmbedder:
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
    state = ServerState(em.emit, kn / "registry.json", embedder=BoomEmbedder())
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
    _build(tmp_path, "a", NOTES_FILES, StubEmbedder())
    _build(tmp_path, "b", NOTES_FILES, StubEmbedder())
    (tmp_path / "registry.json").write_text(json.dumps({
        "a": {"dir": str(tmp_path / "src-a")},
        "b": {"dir": str(tmp_path / "src-b")},
    }), encoding="utf-8")
    em = new_emitter()
    state = ServerState(em.emit, tmp_path / "registry.json", embedder=StubEmbedder())
    server = build_server(state)
    res = _call(server, "retrieve", {"query": QUERY, "packs": ["a", "b"]})
    assert not res.isError
    assert len(res.content) == 2
    assert res.content[0].text.startswith("Commentary (pack: a)")
    assert res.content[1].text.startswith("Commentary (pack: b)")


def test_served_call_uses_the_user_template(kn):
    state = ServerState(new_emitter().emit, kn / "registry.json", embedder=StubEmbedder(),
                        template="From {{pack}}:\n{{passages}}")
    res = _call(build_server(state), "retrieve", {"query": QUERY, "packs": ["kn"]})
    assert res.content[0].text.startswith("From kn:\n[1] b.md > Beta\n")


def test_served_call_honors_top_and_sentences(kn):
    em = new_emitter()
    state = ServerState(em.emit, kn / "registry.json", embedder=StubEmbedder(),
                        reranker=StubReranker("storage"), top_m=2, max_sentences=1)
    _call(build_server(state), "retrieve", {"query": QUERY, "packs": ["kn"]})
    assert_signal(em, "CONTEXT_BLOCK_BUILT", chunk_count=2)


def test_unknown_tool_is_an_error_and_emits_no_tool_called(kn):
    em, state, server = _server(kn)
    res = _call(server, "inspect", {"query": "x"})
    assert res.isError
    assert_no_signal(em, "TOOL_CALLED")


def test_server_module_emits_only_serve_tags():
    src = (PROJECT_ROOT / "sagerag" / "server.py").read_text(encoding="utf-8")
    emitted = {t for t in ("SERVER_STARTED", "TOOLS_LISTED", "TOOL_CALLED", "SERVER_STOPPED") if f'"{t}"' in src}
    assert emitted == {"SERVER_STARTED", "TOOLS_LISTED", "TOOL_CALLED", "SERVER_STOPPED"}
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
    _build(tmp_path, "real", files, OllamaEmbedder(model=REAL_MODEL))
    _register(tmp_path, "real")
    sink = tmp_path / "signals.jsonl"
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "sagerag.server", "--signals-out", str(sink)],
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
                return tools, call

    tools, call = asyncio.run(drive())
    assert [t.name for t in tools.tools] == ["retrieve"]
    assert not call.isError
    text = call.content[0].text
    assert text.startswith("Commentary (pack: real)")
    assert "[1] orbits.md > Orbits" in text and "quasarflux anomaly" in text

    rows = [json.loads(line) for line in sink.read_text(encoding="utf-8").splitlines()]
    tags = [r["tag"] for r in rows]
    assert tags == [
        "SERVER_STARTED", "TOOLS_LISTED", "TOOL_CALLED", "QUERY_RECEIVED", "QUERY_EMBEDDED",
        "DENSE_RANKED", "KEYWORD_RANKED", "RESULTS_FUSED", "CONTEXT_BLOCK_BUILT",
        "RETRIEVE_COMPLETE", "SERVER_STOPPED",
    ]
    by_tag = {r["tag"]: r for r in rows}
    assert by_tag["SERVER_STARTED"]["pack_count"] == 1
    assert by_tag["TOOLS_LISTED"]["tool_count"] == 1
    assert by_tag["TOOL_CALLED"]["packs"] == by_tag["QUERY_RECEIVED"]["packs"] == ["real"]
    assert by_tag["SERVER_STOPPED"]["retrieves_served"] == 1
