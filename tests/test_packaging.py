"""test_packaging.py (sprint 019): the project installs and finds its vocabulary.

Deterministic: the packaged vocabulary matches the repo-root copy, the dev
resolution is unchanged, and the packaged fallback is used when neither cwd nor
the repo root holds the vocabulary (the installed-command case). The real
`pip install` is a gated check, run by hand and recorded in the Built entry.
"""
import tomllib
from pathlib import Path

from sagerag import signals

ROOT = Path(__file__).resolve().parent.parent


def test_packaged_vocab_matches_root():
    assert (ROOT / "sagerag" / "vocab" / "0.7.json").read_bytes() == \
           (ROOT / "signals" / "0.7.json").read_bytes()


def test_load_vocabulary_dev_path_unchanged():
    v = signals.load_vocabulary("signals/0.7.json")
    assert len(v.tags()) == 39


def test_resolve_falls_back_to_packaged(tmp_path, monkeypatch):
    # Simulate an installed command: no repo root, no signals/ in cwd.
    monkeypatch.setattr(signals, "_PROJECT_ROOT", tmp_path)
    monkeypatch.chdir(tmp_path)
    resolved = signals._resolve("signals/0.7.json")
    assert resolved.name == "0.7.json"
    assert "vocab" in resolved.parts
    v = signals.load_vocabulary("signals/0.7.json")
    assert len(v.tags()) == 39


def test_default_template_ships_with_the_package():
    from sagerag.retrieval.presentation import PASSAGES_MARKER, load_template
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert data["tool"]["setuptools"]["package-data"]["sagerag.templates"] == ["*.txt"]
    assert PASSAGES_MARKER in load_template()


def test_pyproject_declares_the_command():
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert data["project"]["name"] == "sagerag"
    assert data["project"]["scripts"]["sagerag"] == "sagerag.cli:main"
    assert "mcp>=1,<2" in data["project"]["dependencies"]
