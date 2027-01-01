"""One presentation (sprints 032-033): passages filled into a template, and the
`--template FILE` option on query, repl, and serve. Deterministic, no backend."""
from dataclasses import replace

import pytest

from sagerag import cli
from sagerag.cli import commands
from sagerag.packs.store import FoundPassage
from sagerag.retrieval.presentation import NO_RESULT, fill_template, load_template
from sagerag.retrieval.search import SearchSettings

ROW = FoundPassage("T", "f.pdf", page=4, section="S")


def test_default_template_has_a_heading_and_no_instruction():
    out = fill_template([ROW, replace(ROW, text="U")], load_template(), pack_name="k")
    assert out == "Commentary (pack: k)\n\n[1] f.pdf p.4 > S\nT\n\n[2] f.pdf p.4 > S\nU\n"


def test_no_passages_says_so():
    assert NO_RESULT in fill_template([], load_template(), pack_name="k")


def test_marker_text_inside_a_passage_is_left_alone():
    row = replace(ROW, text="literal {{pack}} and {{passages}}")
    assert fill_template([row], "{{pack}}: {{passages}}", pack_name="k") == \
        "k: [1] f.pdf p.4 > S\nliteral {{pack}} and {{passages}}"


def test_load_template_errors(tmp_path):
    bad = tmp_path / "bad.txt"
    bad.write_text("no marker here", encoding="utf-8")
    with pytest.raises(ValueError, match="marker"):
        load_template(bad)
    with pytest.raises(ValueError, match="cannot read"):
        load_template(tmp_path / "absent.txt")
    with pytest.raises(ValueError, match="marker"):
        fill_template([ROW], "no marker here")


@pytest.mark.parametrize("argv", [["query", "p", "q"], ["repl"], ["serve"]])
def test_bad_template_exits_1_before_any_model_loads(tmp_path, monkeypatch, capsys, argv):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "registry.json").write_text('{"p": {"dir": "x"}}', encoding="utf-8")
    (tmp_path / "packs" / "p").mkdir(parents=True)
    (tmp_path / "packs" / "p" / "pack.db").write_bytes(b"")
    (tmp_path / "bad.txt").write_text("no marker", encoding="utf-8")

    def loaded(*a, **k):
        raise AssertionError("a model or the server was started")

    import sagerag.server.app as server
    monkeypatch.setattr(commands, "default_embedder", loaded)
    monkeypatch.setattr(server, "serve", loaded)
    assert cli.main([*argv, "--template", "bad.txt"]) == 1
    assert "has no {{passages}} marker" in capsys.readouterr().err


def test_serve_reads_the_template_from_where_it_was_typed(tmp_path, monkeypatch):
    here, project = tmp_path / "here", tmp_path / "project"
    here.mkdir(), project.mkdir()
    (here / "t.txt").write_text("mine {{passages}}", encoding="utf-8")
    monkeypatch.chdir(here)
    seen = {}

    async def fake_serve(settings: SearchSettings, page_limit: int, signals_out: str | None) -> None:
        seen["template"] = settings.template

    import sagerag.server.app as server
    monkeypatch.setattr(server, "serve", fake_serve)
    assert cli.main(["serve", "--dir", str(project), "--template", "t.txt"]) == 0
    assert seen["template"] == "mine {{passages}}"
