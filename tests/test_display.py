"""What a person sees at a terminal, and what a pipe gets (sprint 036).
Deterministic: Rich draws into a string; no terminal, no model."""
import io
import json

import pytest
from rich.console import Console

from sagerag import cli, display

PAGE = {"rel_path": "Book.pdf", "page": 42, "section": "3.5 Patterns", "kind": "paragraph"}


def draw(renderable, width=92, **kw):
    console = Console(file=io.StringIO(), width=width, theme=display._THEME, highlight=False, **kw)
    console.print(renderable, width=width)
    return console.file.getvalue()


def test_passage_shows_source_then_place_then_wrapped_text():
    out = draw(display.passages("sw-arch", [{**PAGE, "text": "word " * 60}])).splitlines()
    assert out[0].rstrip() == "sw-arch  1 passage"
    assert out[2].rstrip() == " 1  Book.pdf"
    assert out[3].rstrip() == "    p.42 · 3.5 Patterns"
    body = [l.rstrip() for l in out[5:] if l.strip()]
    assert len(body) == 4
    assert all(l.startswith("    word") and len(l) <= 92 for l in body)


def test_markdown_is_rendered_not_shown_raw():
    text = "### Key labels\n\n- **Caller**: asks\n\n<!-- image -->\n\n| a | b |\n|---|---|\n| 1 | 2 |"
    out = draw(display.passages("p", [{**PAGE, "text": text}]))
    assert "Key labels" in out and "Caller: asks" in out and "1" in out
    assert not any(raw in out for raw in ("###", "**", "<!--", "|---"))


def test_plain_text_keeps_the_authors_lines():
    row = {"rel_path": "poem.txt", "page": None, "section": None, "text": "One line\r\n    and *one* more"}
    lines = [l.rstrip() for l in draw(display.passages("p", [row])).splitlines()]
    assert "    One line" in lines and "        and *one* more" in lines


def test_document_text_cannot_drive_the_terminal_or_rich():
    row = {"rel_path": "[red]x.txt", "page": None, "section": None, "text": "a\x1b[2Jb \x07[bold]c[/nope]"}
    out = draw(display.passages("p", [row]), color_system=None)
    assert "\x1b" not in out and "\x07" not in out
    assert "[red]x.txt" in out and "[bold]c[/nope]" in out


def test_no_color_leaves_no_color(monkeypatch):
    monkeypatch.setenv("NO_COLOR", "1")
    assert "\x1b[1;36m" not in draw(display.passages("p", [{**PAGE, "text": "x"}]), force_terminal=True)


def test_no_passages_says_so():
    assert "No relevant passage found in p." in draw(display.passages("p", []))


@pytest.fixture
def one_pack(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "registry.json").write_text(json.dumps({"p": {"dir": "x", "label": "voice"}, "q": {"dir": "y"}}))
    d = tmp_path / "packs" / "p"
    d.mkdir(parents=True)
    (d / "pack.db").write_bytes(b"")
    (d / "pack.json").write_text(json.dumps({"name": "p", "chunk_count": 7, "built_at": "2026-12-10T01:02:03Z"}))


def test_packs_is_one_record_per_line_in_a_pipe(one_pack, capsys):
    assert cli.main(["packs"]) == 0
    assert capsys.readouterr().out == "p\t7 chunks\tbuilt 2026-12-10T01:02:03Z\tvoice\nq\tnot built\n"


def test_packs_is_a_table_on_a_screen(one_pack, monkeypatch, capsys):
    monkeypatch.setattr(display, "on_screen", lambda: True)
    assert cli.main(["packs"]) == 0
    lines = [l.split() for l in capsys.readouterr().out.splitlines()]
    assert lines == [["PACK", "CHUNKS", "BUILT", "NOTE"], ["p", "7", "2026-12-10", "voice"], ["q", "not", "built"]]


def test_errors_say_what_to_do_next(one_pack, capsys):
    assert cli.main(["query", "nope", "x"]) == 1
    assert cli.main(["query", "q", "x"]) == 1
    got = capsys.readouterr()
    assert got.out == ""
    assert got.err == ("error: unknown pack name: nope\nPacks: p, q\n"
                       "error: pack not built: q\nBuild it: sagerag build q\n")


def test_build_reports_skips_failures_and_a_last_line(capsys):
    seen = []
    p = display.BuildProgress(lambda tag, **kw: seen.append(tag), "p")
    p("SOURCE_SKIPPED", rel_path="j.bin", reason="no_extractor")
    done = dict(sources_built=2, sources_unchanged=0, sources_removed=0, sources_skipped=1, chunk_count=1)
    p("BUILD_COMPLETE", **done, elapsed_seconds=125.0, exit_code=2)
    p("EMBED_FAILED", model="m", reason="down")
    p("BUILD_COMPLETE", **done, elapsed_seconds=1.0, exit_code=1)
    assert seen == ["SOURCE_SKIPPED", "BUILD_COMPLETE", "EMBED_FAILED", "BUILD_COMPLETE"]
    assert capsys.readouterr().err.splitlines() == [
        "skipped j.bin (no extractor)", "p: 1 chunk; documents: 2 built, 1 skipped; 2m 5s",
        "error: cannot embed with m: down", "error: p was not built"]


def test_repl_opens_with_every_hint_and_help_repeats_them(one_pack, monkeypatch, capsys):
    typed = iter([":top 3", ":help", ":q"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(typed))
    monkeypatch.setattr(cli, "_load_models", lambda: (object(), None))
    assert cli.main(["repl"]) == 0
    got = capsys.readouterr()
    for screen in (got.err, got.out):
        text = " ".join(screen.split())
        for hint in ("Type a question", "Current pack: p", ":<pack>", ":packs", ":top <k>", ":sentences <n>|off",
                     ":compress <score>|off", "0 to 1", ":help", ":q"):
            assert hint in text
    assert "(now 8)" in got.err and "(now 3)" in got.out
