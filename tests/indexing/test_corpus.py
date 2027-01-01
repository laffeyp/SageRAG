"""test_corpus.py -- the corpus manifest and `sagerag fetch`.

Offline by default: the fetch-logic tests monkeypatch `corpus._download`, so the
fast suite needs no network. One test actually fetches a Project Gutenberg text;
it carries the `through_real` marker and is excluded from the fast run.
"""
import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from sagerag.indexing import corpus

ROOT = Path(__file__).resolve().parents[2]


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _write_manifest(tmp_path: Path, packs: dict) -> Path:
    p = tmp_path / "corpus.json"
    p.write_text(json.dumps({"version": 1, "packs": packs}), encoding="utf-8")
    return p


def test_project_manifest_matches_disk():
    """corpus.json is faithful to the files in corpora/: every document present
    with a matching sha256. Skipped where corpora/ is not populated (a fresh
    clone before `sagerag fetch`)."""
    corpora = ROOT / "corpora"
    if not corpora.exists():
        pytest.skip("corpora/ not populated in this checkout")
    manifest = corpus.load_manifest(ROOT / "corpus.json")
    checked = 0
    for pack_name, pack in manifest["packs"].items():
        for doc in pack["documents"]:
            f = corpora / pack_name / doc["path"]
            assert f.is_file(), f"missing on disk: {pack_name}/{doc['path']}"
            assert corpus.sha256_file(f) == doc["sha256"], f"sha256 drift: {pack_name}/{doc['path']}"
            checked += 1
    assert checked == 18  # 5 packs, 18 documents (sprint 016)


def test_the_manifest_links_only_to_books_that_are_free_to_share():
    manifest = corpus.load_manifest(ROOT / "corpus.json")
    sources = [doc["source"] for pack in manifest["packs"].values() for doc in pack["documents"]]
    for url in (urlsplit(s["url"]) for s in sources if s["kind"] == "url"):
        gutenberg = url.netloc == "www.gutenberg.org"
        pro_git = url.netloc == "github.com" and url.path.startswith("/progit/")
        assert gutenberg or pro_git, url.geturl()


def test_present_file_is_skipped_not_downloaded(tmp_path, monkeypatch):
    body = b"already here\n"
    dest = tmp_path / "corpora" / "p" / "a.txt"
    dest.parent.mkdir(parents=True)
    dest.write_bytes(body)
    manifest = {"packs": {"p": {"type": "knowledge", "documents": [
        {"path": "a.txt", "title": "A", "sha256": _sha(body),
         "source": {"kind": "url", "url": "http://example.invalid/a.txt"}}]}}}

    def _boom(url, d):
        raise AssertionError("download must not run for a present, hash-matching file")
    monkeypatch.setattr(corpus, "_download", _boom)

    res = corpus.fetch_corpus(manifest, tmp_path / "corpora")
    assert res.present == ["p/a.txt"]
    assert res.fetched == []
    assert res.exit_code() == 0


def test_url_document_downloaded_and_verified(tmp_path, monkeypatch):
    body = b"fetched body\n"
    manifest = {"packs": {"p": {"type": "knowledge", "documents": [
        {"path": "b.txt", "title": "B", "sha256": _sha(body),
         "source": {"kind": "url", "url": "http://example.invalid/b.txt"}}]}}}

    def _fake(url, d):
        Path(d).parent.mkdir(parents=True, exist_ok=True)
        Path(d).write_bytes(body)
    monkeypatch.setattr(corpus, "_download", _fake)

    res = corpus.fetch_corpus(manifest, tmp_path / "corpora")
    assert res.fetched == ["p/b.txt"]
    assert res.mismatch == []
    assert (tmp_path / "corpora" / "p" / "b.txt").read_bytes() == body
    assert res.exit_code() == 0


def test_hash_mismatch_is_flagged(tmp_path, monkeypatch):
    manifest = {"packs": {"p": {"type": "knowledge", "documents": [
        {"path": "c.txt", "title": "C", "sha256": _sha(b"expected"),
         "source": {"kind": "url", "url": "http://example.invalid/c.txt"}}]}}}

    def _fake(url, d):
        Path(d).parent.mkdir(parents=True, exist_ok=True)
        Path(d).write_bytes(b"something else")  # wrong bytes -> sha mismatch
    monkeypatch.setattr(corpus, "_download", _fake)

    res = corpus.fetch_corpus(manifest, tmp_path / "corpora")
    assert res.mismatch == ["p/c.txt"]
    assert res.exit_code() == 2


def test_local_source_missing_is_reported_not_fatal(tmp_path, monkeypatch):
    manifest = {"packs": {"books": {"type": "knowledge", "documents": [
        {"path": "k.pdf", "title": "K", "sha256": "00",
         "source": {"kind": "local", "reason": "no redistributable free source"}}]}}}
    monkeypatch.setattr(corpus, "_download",
                        lambda u, d: (_ for _ in ()).throw(AssertionError("no fetch for local")))
    res = corpus.fetch_corpus(manifest, tmp_path / "corpora")
    assert res.missing_local == ["books/k.pdf"]
    assert res.failed == []
    assert res.exit_code() == 2


@pytest.mark.through_real
def test_fetch_real_gutenberg_text(tmp_path):
    """Really download one Gutenberg text and verify it against the manifest sha256."""
    manifest = corpus.load_manifest(ROOT / "corpus.json")
    strunk = next(d for d in manifest["packs"]["writing"]["documents"]
                  if d["path"] == "elements-of-style.txt")
    one = {"packs": {"writing": {"type": "knowledge", "documents": [strunk]}}}
    res = corpus.fetch_corpus(one, tmp_path / "corpora")
    assert res.fetched == ["writing/elements-of-style.txt"], res
    got = corpus.sha256_file(tmp_path / "corpora" / "writing" / "elements-of-style.txt")
    assert got == strunk["sha256"]
    assert res.exit_code() == 0
