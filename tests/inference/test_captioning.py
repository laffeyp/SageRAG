"""Sprint 008: figures stored, captioned, and retrievable.

(a) unit: OllamaVLMCaptioner with urllib monkeypatched; StubCaptioner.
(b) deterministic build: stub extractor + StubEmbedder + StubCaptioner, no docling, no VLM.
(c) integration: the Kleppmann PDF through DoclingExtractor, OllamaEmbedder, and a real VLM;
    skips if docling, Ollama, the embedding model, or the VLM is absent.
"""
import base64
import hashlib
import io
import json
import random
import shutil
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from sagerag.document import DecorativeFigure, ExtractResult, Figure
from sagerag.indexing.build import build_pack
from sagerag.inference import captioning
from sagerag.inference.captioning import (
    OllamaVLMCaptioner,
    StubCaptioner,
    default_captioner,
)
from sagerag.inference.embedding import Embedder
from sagerag.ingestion.docling import DECORATIVE_CLASSES, DoclingExtractor
from sagerag.packs.schema import connect
from sagerag.signals import assert_no_signal, assert_signal, new_emitter

ROOT = Path(__file__).resolve().parents[2]
PDFS = sorted((ROOT / "corpora" / "books").glob("Martin-Kleppmann*.pdf"))
EMBED_MODEL = "embeddinggemma-2:latest"
VLM = "qwen2.5vl:7b"
PNG = b"\x89PNG\r\n\x1a\nfake-image-bytes"
DIM = 768


# ---------- (a) unit ----------

class _Resp:
    def __init__(self, payload):
        self._b = json.dumps(payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self._b


def test_ollama_captioner_request_shape_and_parse(monkeypatch):
    seen = {}

    def fake_urlopen(req, timeout=None):
        seen["url"] = req.full_url
        seen["method"] = req.get_method()
        seen["body"] = json.loads(req.data.decode())
        seen["ctype"] = req.get_header("Content-type")
        return _Resp({"response": "  A leader-follower diagram.  ", "done": True})

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    cap = OllamaVLMCaptioner("vlm-x", base_url="http://h:1/")
    out = cap(PNG, "Figure 5-1. Leader-based replication")
    assert out == "A leader-follower diagram."
    assert cap.model == "vlm-x"
    assert seen["url"] == "http://h:1/api/generate" and seen["method"] == "POST"
    assert seen["ctype"] == "application/json"
    b = seen["body"]
    assert b["model"] == "vlm-x" and b["stream"] is False
    assert b["images"] == [base64.b64encode(PNG).decode()]
    assert "Figure 5-1. Leader-based replication" in b["prompt"]
    assert "diagram" in b["prompt"]


def test_ollama_captioner_no_context_prompt_is_instruction_only(monkeypatch):
    seen = {}
    monkeypatch.setattr(
        urllib.request, "urlopen",
        lambda req, timeout=None: (seen.update(b=json.loads(req.data.decode())), _Resp({"response": "x"}))[1],
    )
    OllamaVLMCaptioner("m")(PNG, "")
    assert seen["b"]["prompt"] == captioning.INSTRUCTION


def test_ollama_captioner_raises_on_http_and_connection_error(monkeypatch):
    def http_err(req, timeout=None):
        raise urllib.error.HTTPError(req.full_url, 404, "not found", {}, io.BytesIO(b"{}"))

    monkeypatch.setattr(urllib.request, "urlopen", http_err)
    with pytest.raises(urllib.error.HTTPError):
        OllamaVLMCaptioner("m")(PNG, "")

    def conn_err(req, timeout=None):
        raise urllib.error.URLError("refused")

    monkeypatch.setattr(urllib.request, "urlopen", conn_err)
    with pytest.raises(urllib.error.URLError):
        OllamaVLMCaptioner("m")(PNG, "")


def test_ollama_captioner_rejects_empty_response(monkeypatch):
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=None: _Resp({"response": " "}))
    with pytest.raises(ValueError):
        OllamaVLMCaptioner("m")(PNG, "")


def test_stub_captioner_is_deterministic():
    s = StubCaptioner()
    assert s(PNG, "ctx") == s(PNG, "ctx") and "ctx" in s(PNG, "ctx") and s.model == "stub-vlm"


def test_default_captioner_is_ollama_vlm():
    c = default_captioner()
    assert isinstance(c, OllamaVLMCaptioner) and c.model


def test_module_imports_without_vision_backend():
    src = (ROOT / "sagerag" / "inference" / "captioning.py").read_text()
    top = [l for l in src.splitlines() if l.startswith(("import ", "from ")) and not l.startswith("from sagerag")]
    assert not any(("torch" in l or "PIL" in l or "docling" in l or "ollama" in l) for l in top)


# ---------- (b) deterministic build ----------

class StubEmbedder(Embedder):
    model = "stub"
    adapter = "stub"

    def __call__(self, texts):
        out = []
        for t in texts:
            seed = int.from_bytes(hashlib.sha256(t.encode()).digest()[:8], "big")
            rng = random.Random(seed)
            out.append([rng.uniform(-1, 1) for _ in range(DIM)])
        return out


class FigureExtractor:
    engine = "stubfig"

    def __init__(self, n_figures=1):
        self.n = n_figures

    def extract(self, path):
        figs = [
            Figure(PNG + bytes([i]), 7 + i, '{"l":1,"t":2,"r":3,"b":4}', "Figure 1. A leader and followers")
            for i in range(self.n)
        ]
        return ExtractResult("# Title\n\nsome body text about replication\n", 2, 0, self.n, self.engine, figs)


def _build(tmp_path, extractor, captioner):
    src = tmp_path / "src"
    src.mkdir(parents=True)
    (src / "book.pdf").write_bytes(b"x")
    pack_path = tmp_path / "packs" / "p" / "pack.db"
    em = new_emitter()
    code = build_pack(
        pack_name="p", source_dir=src, pack_path=pack_path,
        emit=em.emit, embedder=StubEmbedder(), extractor=extractor, captioner=captioner,
    )
    return em, code, pack_path


def test_stub_figure_is_stored_captioned_embedded_and_linked(tmp_path):
    em, code, pack_path = _build(tmp_path, FigureExtractor(), StubCaptioner())
    assert code == 0
    assert_signal(em, "SOURCE_EXTRACTED", rel_path="book.pdf", figure_count=1)
    assert_signal(em, "FIGURE_CAPTIONED", rel_path="book.pdf", page=7, model="stub-vlm")
    assert_no_signal(em, "FIGURE_UNCAPTIONED")
    tags = [s.tag for s in em.snapshot()]
    assert tags.index("FIGURE_CAPTIONED") < tags.index("SOURCE_CHUNKED")

    assert (pack_path.parent / "figures" / "1.png").read_bytes() == PNG + b"\x00"
    conn = connect(pack_path)
    try:
        fig = conn.execute("SELECT source_id, page, bbox, caption, image_path, chunk_id FROM figures").fetchall()
        assert len(fig) == 1
        _, page, bbox, caption, image_path, chunk_id = fig[0]
        assert page == 7 and json.loads(bbox)["r"] == 3
        assert image_path == "figures/1.png" and (pack_path.parent / image_path).exists()
        text, kind = conn.execute("SELECT text, kind FROM chunks WHERE id = ?", (chunk_id,)).fetchone()
        assert kind == "figure_caption" and text == caption and "leader and followers" in text
        assert conn.execute("SELECT count(*) FROM vec_chunks WHERE rowid = ?", (chunk_id,)).fetchone()[0] == 1
        kinds = [r[0] for r in conn.execute("SELECT kind FROM chunks ORDER BY id")]
        assert kinds.count("figure_caption") == 1 and set(kinds) <= {"paragraph", "figure_caption"}
        n_chunks = conn.execute("SELECT count(*) FROM chunks").fetchone()[0]
        assert n_chunks == conn.execute("SELECT count(*) FROM vec_chunks").fetchone()[0]
        assert assert_signal(em, "BUILD_COMPLETE").payload["chunk_count"] == n_chunks
        hit = conn.execute(
            "SELECT c.kind FROM fts_chunks f JOIN chunks c ON c.id = f.rowid WHERE fts_chunks MATCH 'followers'"
        ).fetchall()
        assert ("figure_caption",) in hit
    finally:
        conn.close()


def test_no_captioner_or_failing_captioner_keeps_figure_uncaptioned(tmp_path, monkeypatch):
    class Boom:
        model = "boom"

        def __call__(self, image_png, context):
            raise ConnectionError("vlm down")

    em, code, pack_path = _build(tmp_path, FigureExtractor(2), Boom())
    assert code == 0
    assert len([s for s in em.snapshot() if s.tag == "FIGURE_UNCAPTIONED"]) == 2
    assert_signal(em, "FIGURE_UNCAPTIONED", page=7)
    assert "ConnectionError" in assert_signal(em, "FIGURE_UNCAPTIONED").payload["reason"]
    assert_no_signal(em, "FIGURE_CAPTIONED")
    conn = connect(pack_path)
    try:
        rows = conn.execute("SELECT image_path, chunk_id, caption FROM figures").fetchall()
        assert len(rows) == 2 and all(r[1] is None for r in rows)
        assert all((pack_path.parent / r[0]).exists() for r in rows)
        assert rows[0][2] == "Figure 1. A leader and followers"  # nearby caption kept
        assert conn.execute("SELECT count(*) FROM chunks WHERE kind = 'figure_caption'").fetchone()[0] == 0
    finally:
        conn.close()

    # With no captioner and captions not asked for, no vision model is ever made.
    monkeypatch.setattr("sagerag.indexing.build.default_captioner", lambda: pytest.fail("a captioner was made"))
    em2, _, _ = _build(tmp_path / "n", FigureExtractor(), None)
    assert_signal(em2, "FIGURE_UNCAPTIONED", reason="captions_off")


def test_caption_timeout_default_override_and_env(monkeypatch):
    monkeypatch.delenv("SAGERAG_CAPTION_TIMEOUT", raising=False)
    assert captioning.DEFAULT_CAPTION_TIMEOUT == 90.0
    assert OllamaVLMCaptioner("m").timeout == 90.0
    assert OllamaVLMCaptioner("m", timeout=5.0).timeout == 5.0
    monkeypatch.setenv("SAGERAG_CAPTION_TIMEOUT", "12.5")
    assert OllamaVLMCaptioner("m").timeout == 12.5
    assert OllamaVLMCaptioner("m", timeout=5.0).timeout == 5.0  # argument beats env


def test_caption_timeout_on_first_figure_does_not_abort_the_rest(tmp_path):
    class SlowCaptioner:
        """Raises a timeout on the first call, then captions like the stub."""

        model = "slow-vlm"

        def __init__(self):
            self.calls = 0
            self._ok = StubCaptioner()

        def __call__(self, image_png, context):
            self.calls += 1
            if self.calls == 1:
                raise TimeoutError("timed out")
            return self._ok(image_png, context)

    cap = SlowCaptioner()
    em, code, pack_path = _build(tmp_path, FigureExtractor(2), cap)
    assert code == 0 and cap.calls == 2
    unc = [s for s in em.snapshot() if s.tag == "FIGURE_UNCAPTIONED"]
    assert len(unc) == 1 and unc[0].payload["page"] == 7
    assert "TimeoutError" in unc[0].payload["reason"] and "timed out" in unc[0].payload["reason"]
    cap_sigs = [s for s in em.snapshot() if s.tag == "FIGURE_CAPTIONED"]
    assert len(cap_sigs) == 1 and cap_sigs[0].payload["page"] == 8
    assert_signal(em, "BUILD_COMPLETE", exit_code=0)

    conn = connect(pack_path)
    try:
        rows = conn.execute("SELECT page, image_path, chunk_id, caption FROM figures ORDER BY id").fetchall()
        assert len(rows) == 2
        assert all((pack_path.parent / r[1]).exists() for r in rows)
        assert rows[0][0] == 7 and rows[0][2] is None  # timed out: stored, no figure_caption chunk
        assert rows[0][3] == "Figure 1. A leader and followers"
        assert rows[1][0] == 8 and rows[1][2] is not None  # second figure captioned
        assert conn.execute("SELECT count(*) FROM chunks WHERE kind='figure_caption'").fetchone()[0] == 1
    finally:
        conn.close()


def test_unrendered_figures_are_still_accounted(tmp_path):
    class NoImage(FigureExtractor):
        def extract(self, path):
            r = super().extract(path)
            r.figure_count = 3  # 1 rendered + 2 the extractor could not image
            return r

    em, _, _ = _build(tmp_path, NoImage(), StubCaptioner())
    sigs = [s for s in em.snapshot() if s.tag in ("FIGURE_CAPTIONED", "FIGURE_UNCAPTIONED")]
    assert len(sigs) == 3
    assert [s.payload["reason"] for s in sigs if s.tag == "FIGURE_UNCAPTIONED"] == ["no_image"] * 2


class DecorativeExtractor(FigureExtractor):
    """One content figure (page 7) plus one decorative logo (page 1)."""

    def extract(self, path):
        r = super().extract(path)
        r.decoratives = [DecorativeFigure(page=1, reason="logo")]
        return r


def test_decorative_figure_is_skipped_not_stored_or_captioned(tmp_path):
    em, code, pack_path = _build(tmp_path, DecorativeExtractor(), StubCaptioner())
    assert code == 0
    assert_signal(em, "FIGURE_SKIPPED", rel_path="book.pdf", page=1, reason="logo")
    assert len([s for s in em.snapshot() if s.tag == "FIGURE_SKIPPED"]) == 1
    assert_signal(em, "SOURCE_EXTRACTED", rel_path="book.pdf", figure_count=1)
    tags = [s.tag for s in em.snapshot()]
    assert tags.index("SOURCE_EXTRACTED") < tags.index("FIGURE_SKIPPED") < tags.index("SOURCE_CHUNKED")
    assert len([s for s in em.snapshot() if s.tag == "FIGURE_CAPTIONED"]) == 1
    assert_signal(em, "FIGURE_CAPTIONED", page=7)
    assert_no_signal(em, "FIGURE_UNCAPTIONED")
    assert (pack_path.parent / "figures" / "1.png").exists()
    assert not (pack_path.parent / "figures" / "2.png").exists()
    conn = connect(pack_path)
    try:
        rows = conn.execute("SELECT page, chunk_id FROM figures").fetchall()
        assert len(rows) == 1 and rows[0][0] == 7 and rows[0][1] is not None  # no page-1 row
        assert conn.execute("SELECT count(*) FROM chunks WHERE kind='figure_caption'").fetchone()[0] == 1
        kind, = conn.execute("SELECT kind FROM chunks WHERE id=?", (rows[0][1],)).fetchone()
        assert kind == "figure_caption"
        assert conn.execute("SELECT count(*) FROM vec_chunks WHERE rowid=?", (rows[0][1],)).fetchone()[0] == 1
    finally:
        conn.close()


def test_decorative_class_policy():
    assert DECORATIVE_CLASSES == {"logo", "icon", "bar_code", "qr_code", "signature", "stamp", "page_thumbnail"}
    for keep in ("bar_chart", "flow_chart", "photograph", "other", "engineering_drawing", "screenshot"):
        assert keep not in DECORATIVE_CLASSES


# ---------- (c) integration ----------

def _ollama_models():
    try:
        with urllib.request.urlopen("http://localhost:11434/api/tags", timeout=3) as r:
            return [m["name"] for m in json.loads(r.read())["models"]]
    except Exception:
        return []


def test_kleppmann_figures_captioned_by_real_vlm(tmp_path):
    pytest.importorskip("docling")
    if not PDFS:
        pytest.skip("Kleppmann PDF not in corpora/books")
    models = _ollama_models()
    if EMBED_MODEL not in models:
        pytest.skip(f"Ollama unreachable or {EMBED_MODEL} not installed")
    if VLM not in models:
        pytest.skip(f"vision model {VLM} not installed (ollama pull {VLM})")
    from sagerag.inference.embedding import OllamaEmbedder

    src = tmp_path / "src"
    src.mkdir()
    shutil.copy(PDFS[0], src / "ddia.pdf")
    pack_path = tmp_path / "packs" / "ddia" / "pack.db"
    em = new_emitter()
    code = build_pack(
        pack_name="ddia", source_dir=src, pack_path=pack_path, emit=em.emit,
        embedder=OllamaEmbedder(EMBED_MODEL), extractor=DoclingExtractor(), captioner=OllamaVLMCaptioner(VLM),
    )
    sigs = em.snapshot()
    for s in sigs:
        if s.tag.startswith(("FIGURE", "SOURCE_E", "SOURCE_CH", "BUILD_C")):
            print(s.tag, {k: v for k, v in s.payload.items() if k != "content_hash"})
    assert code == 0
    ext = assert_signal(em, "SOURCE_EXTRACTED", rel_path="ddia.pdf", engine="docling").payload
    captioned = [s for s in sigs if s.tag == "FIGURE_CAPTIONED"]
    uncaptioned = [s for s in sigs if s.tag == "FIGURE_UNCAPTIONED"]
    skipped = [s for s in sigs if s.tag == "FIGURE_SKIPPED"]
    print("FIGURE_SKIPPED reasons:", sorted(s.payload["reason"] for s in skipped))
    assert skipped and all(s.payload["reason"] in DECORATIVE_CLASSES for s in skipped)
    assert ext["figure_count"] < 115  # sprint-008 count before decoratives were removed
    assert len(captioned) >= 20
    assert len(captioned) + len(uncaptioned) == ext["figure_count"]

    conn = connect(pack_path)
    try:
        rows = conn.execute("SELECT image_path, chunk_id FROM figures").fetchall()
        assert len(rows) == len(captioned) + len([u for u in uncaptioned if u.payload["reason"] != "no_image"])
        assert all((pack_path.parent / p).exists() for p, _ in rows)
        linked = [c for _, c in rows if c is not None]
        assert len(linked) == len(captioned)
        for cid in linked:
            assert conn.execute("SELECT kind FROM chunks WHERE id=?", (cid,)).fetchone()[0] == "figure_caption"
            assert conn.execute("SELECT count(*) FROM vec_chunks WHERE rowid=?", (cid,)).fetchone()[0] == 1
        hits = conn.execute(
            "SELECT c.kind, c.text FROM fts_chunks f JOIN chunks c ON c.id = f.rowid "
            "WHERE fts_chunks MATCH 'replication OR diagram'"
        ).fetchall()
        assert any(k == "figure_caption" for k, _ in hits)
        n = conn.execute("SELECT count(*) FROM chunks").fetchone()[0]
        assert n == assert_signal(em, "BUILD_COMPLETE").payload["chunk_count"]
        print("EXAMPLE CAPTION:", conn.execute("SELECT text FROM chunks WHERE kind='figure_caption' LIMIT 1").fetchone()[0])
    finally:
        conn.close()
