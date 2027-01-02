"""Sprint 005: the Embedder interface and its adapters.

Unit test: OllamaEmbedder with the HTTP layer patched (no network).
Integration tests: a real Ollama and a real sentence-transformers install; each
skips when its backend is absent.
"""
import io
import json
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from sagerag.indexing.build import BuildSettings, BuildTools, build_pack
from sagerag.inference.embedding import (
    OllamaEmbedder,
    SentenceTransformerEmbedder,
    default_embedder,
)
from sagerag.packs.schema import connect
from sagerag.signals import assert_signal, new_emitter

OLLAMA_URL = "http://localhost:11434"
INSTALLED_MODEL = "embeddinggemma-2:latest"
FIXTURES = Path(__file__).parents[1] / "fixtures" / "knowledge"


class _FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_ollama_embedder_request_and_parse(monkeypatch):
    seen = {}

    def fake_urlopen(req, timeout=None):
        seen["url"] = req.full_url
        seen["method"] = req.get_method()
        seen["body"] = json.loads(req.data.decode("utf-8"))
        return _FakeResponse(json.dumps({"model": "m", "embeddings": [[1, 2.5], [3, 4]]}).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    emb = OllamaEmbedder("m", base_url="http://example:1234/")
    out = emb(["a", "b"])
    assert seen["url"] == "http://example:1234/api/embed"
    assert seen["method"] == "POST"
    assert seen["body"] == {"model": "m", "input": ["a", "b"]}
    assert out == [[1.0, 2.5], [3.0, 4.0]]
    assert all(isinstance(x, float) for v in out for x in v)
    assert emb.model == "m" and emb.adapter == "ollama"


QWEN_INSTRUCTION = "Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery:"


@pytest.mark.parametrize(
    ("model", "before_a_query"),
    [
        ("qwen3-embedding", QWEN_INSTRUCTION),
        ("qwen3-embedding:0.6b", QWEN_INSTRUCTION),
        ("someone/qwen3-embedding:8b", QWEN_INSTRUCTION),
        ("nomic-embed-text", ""),
    ],
)
def test_ollama_sends_an_instruction_with_a_query_and_none_with_a_document(
    monkeypatch: pytest.MonkeyPatch, model: str, before_a_query: str
) -> None:
    sent = []

    def fake_urlopen(req: urllib.request.Request, timeout: float | None = None) -> _FakeResponse:
        sent.append(json.loads(req.data.decode("utf-8"))["input"])
        return _FakeResponse(json.dumps({"embeddings": [[1.0]]}).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    embedder = OllamaEmbedder(model)
    assert embedder.embed_query("how do otters swim") == [1.0]
    embedder(["how do otters swim"])
    assert sent == [[before_a_query + "how do otters swim"], ["how do otters swim"]]


def test_ollama_base_url_resolution(monkeypatch):
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    assert OllamaEmbedder("m").base_url == "http://localhost:11434"
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://envhost:9")
    assert OllamaEmbedder("m").base_url == "http://envhost:9"
    assert OllamaEmbedder("m", base_url="http://arg:1").base_url == "http://arg:1"


def test_ollama_connection_error_propagates(monkeypatch):
    def refuse(req, timeout=None):
        raise urllib.error.URLError("refused")

    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    with pytest.raises(urllib.error.URLError):
        OllamaEmbedder("m")(["x"])


def _ollama_has_model():
    try:
        with urllib.request.urlopen(f"{OLLAMA_URL}/api/tags", timeout=3) as r:
            names = {m["name"] for m in json.loads(r.read())["models"]}
    except Exception:
        pytest.skip("Ollama unreachable at http://localhost:11434")
    if INSTALLED_MODEL not in names:
        pytest.skip(f"{INSTALLED_MODEL} not installed in Ollama")


def test_ollama_real_embed():
    _ollama_has_model()
    emb = OllamaEmbedder(INSTALLED_MODEL, base_url=OLLAMA_URL)
    out = emb(["hello world", "a second, longer string about vectors"])
    assert len(out) == 2
    assert len(out[0]) == len(out[1]) > 0
    assert all(isinstance(x, float) for v in out for x in v)
    assert out[0] != out[1]


def test_build_pack_through_real_ollama(tmp_path):
    _ollama_has_model()
    emb = OllamaEmbedder(INSTALLED_MODEL, base_url=OLLAMA_URL)
    em = new_emitter()
    pack_path = tmp_path / "demo" / "pack.db"
    code = build_pack("demo", FIXTURES, pack_path, BuildSettings(), BuildTools(emb), em.emit)
    assert code == 2  # blob.bin skipped
    assert_signal(em, "EMBED_BATCH_REQUESTED", model=INSTALLED_MODEL)
    returned = assert_signal(em, "EMBED_BATCH_RETURNED").payload
    pj = json.loads((pack_path.parent / "pack.json").read_text())
    assert pj["embedding"] == {"model": INSTALLED_MODEL, "adapter": "ollama", "dim": returned["dim"]}
    conn = connect(pack_path)
    try:
        assert conn.execute("SELECT count(*) FROM vec_chunks").fetchone()[0] >= 2
    finally:
        conn.close()


def test_sentence_transformer_embedder():
    pytest.importorskip("sentence_transformers")
    emb = default_embedder()  # downloads the model on first use
    assert isinstance(emb, SentenceTransformerEmbedder)
    assert emb.model == "Qwen/Qwen3-Embedding-0.6B" and emb.adapter == "sentence-transformers"
    out = emb(["hello", "world"])
    assert len(out) == 2 and len(out[0]) == len(out[1]) > 0


def test_sentence_transformer_missing_import_is_clear(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def deny(name, *a, **k):
        if name == "sentence_transformers":
            raise ImportError("no module")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", deny)
    with pytest.raises(ImportError, match="pip install sentence-transformers"):
        SentenceTransformerEmbedder()
