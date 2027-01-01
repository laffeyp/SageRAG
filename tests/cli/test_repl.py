"""The read loop, typed at: every line it prints, on stdout and on stderr."""

import json
import sys
import threading
from collections.abc import Callable
from pathlib import Path

import pytest

from sagerag import cli
from sagerag.cli import commands, display, repl
from sagerag.document import Passage
from sagerag.inference.embedding import Embedder
from sagerag.packs import store
from sagerag.packs.registry import PackInfo
from sagerag.packs.store import IndexedSource, PackStore, Page

LOAD_SEARCH = "load_search"
LOAD_PRUNER = "load_compressor"
CTRL_C = "^C"
CTRL_D = "^D"

Typed = Callable[..., tuple[int, str, str]]


class StubEmbedder(Embedder):
    model = adapter = "stub"

    def __call__(self, texts: list[str]) -> list[list[float]]:
        if "interrupt" in texts:
            raise KeyboardInterrupt
        return [[1.0, 0.0, 0.0, 0.0] for _ in texts]


class StubReranker:
    """The more a text says "storage", the higher it scores."""

    model = adapter = "stub"

    def __call__(self, query: str, passages: list[str]) -> list[float]:
        return [float(p.lower().count("storage")) for p in passages]


class StubPruner:
    """Keeps the first sentence."""

    model = adapter = "stub"

    def prune(self, query: str, text: str, floor: float, title: str | None = None) -> str:
        return text.split(". ")[0].rstrip(".") + "."


class Keyboard:
    """What is typed, echoed as a terminal shows it. Ctrl-D follows the last line."""

    def __init__(self, lines: tuple[str, ...], on_read: Callable[[str], object]) -> None:
        self._lines = list(lines)
        self._on_read = on_read

    def isatty(self) -> bool:
        return False

    def readline(self) -> str:
        line = self._lines.pop(0) if self._lines else CTRL_D
        self._on_read(line)
        sys.stdout.write(line if line in (CTRL_C, CTRL_D) else line + "\n")
        if line == CTRL_C:
            raise KeyboardInterrupt
        return "" if line == CTRL_D else line + "\n"


def make_pack(
    root: Path, name: str, rel_path: str, pages: list[tuple[int, str]], passages: list[Passage]
) -> None:
    folder = root / "packs" / name
    with PackStore.create(folder / "pack.db", 4, "test") as store:
        store.save(
            IndexedSource(
                rel_path, rel_path, "x", pages, passages,
                [f"{rel_path} > {p.section or ''}" for p in passages],
                [[1.0, i / 10, 0.0, 0.0] for i in range(len(passages))], [],
            )
        )
        store.finish({})
    PackInfo(name=name, embedding_model="stub", embedding_adapter="stub", embedding_dim=4).write(folder)


def replace_loader(monkeypatch: pytest.MonkeyPatch, name: str, loader: Callable[[], object]) -> None:
    monkeypatch.setattr(commands, name, loader)
    monkeypatch.setattr(repl, name, loader)


@pytest.fixture(autouse=True)
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Two built packs, `alpha` in pages and `beta` in parts, and `gamma`, registered only."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("COLUMNS", "80")
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    monkeypatch.delenv("TTY_COMPATIBLE", raising=False)
    (tmp_path / "registry.json").write_text(json.dumps({n: {"dir": n} for n in ("alpha", "beta", "gamma")}))
    make_pack(
        tmp_path, "alpha", "Book.pdf", [(1, "Page one."), (2, "Page two."), (3, "Page three.")],
        [
            Passage("Storage is kept in one place. Storage is safe.", ("Patterns",), 1),
            Passage("A mapper moves rows. Storage stays apart.", ("Patterns", "Mapper"), 3),
        ],
    )
    make_pack(
        tmp_path, "beta", "notes.txt", [(1, "Part one."), (2, "Part two.")],
        [Passage("Storage notes. More notes.", part=2)],
    )
    monkeypatch.setattr(display, "missing_parts", lambda *names: [])
    monkeypatch.setattr(display, "quiet_libraries", lambda downloading=False: None)
    replace_loader(monkeypatch, LOAD_SEARCH, lambda: (StubEmbedder(), StubReranker(), None))
    replace_loader(monkeypatch, LOAD_PRUNER, StubPruner)
    return tmp_path


@pytest.fixture
def type_at(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> Typed:
    """Run `sagerag repl`, type the lines, and give (exit code, stdout, stderr)."""

    def run(
        *lines: str, options: tuple[str, ...] | list[str] = (), on_read: Callable[[str], object] = lambda line: None
    ) -> tuple[int, str, str]:
        monkeypatch.setattr(sys, "stdin", Keyboard(lines, on_read))
        code = cli.main(["repl", *options])
        got = capsys.readouterr()
        return code, got.out, got.err

    return run


def tags(path: Path) -> list[str]:
    return [json.loads(line)["tag"] for line in path.read_text().splitlines()]


def hints(packs: str = "alpha", top: str = "8", sentences: str = "off", compress: str = "off") -> str:
    """The list of commands as it stands on an 80-column screen."""
    rows = [
        "  :<pack>                 switch to another pack",
        "  :open <n>               read the whole page passage n came from",
        "  :next, :back            turn the page",
        "  :packs                  list the packs",
        f"  :top <k>                return k passages per question (now {top})",
        "  :sentences <n>|off      keep the n most relevant sentences of each passage",
        f"                          (now {sentences})",
        "  :compress <score>|off   drop sentences scoring below this, 0 to 1; try 0.3 to",
        f"                          0.5 (now {compress})",
        "  :help                   show this list",
        "  :q                      quit",
    ]
    return (
        "Type a question to get the passages that match it. They are the documents' own\n"
        "words; no LLM writes an answer.\n"
        "\n"
        "Packs:         alpha, beta\n"
        f"Current pack:  {packs}\n"
        "\n"
        "Commands:\n" + "".join(row.ljust(80) + "\n" for row in rows)
    )


def opening(**settings: str) -> str:
    return f"SageRAG: search your own documents.\n\n{hints(**settings)}\n"


ALPHA_1 = "[1] Book.pdf p.1 > Patterns\n"
ALPHA_2 = "[2] Book.pdf p.3 > Patterns > Mapper\n"
WHOLE = (
    "Commentary (pack: alpha)\n\n"
    f"{ALPHA_1}Storage is kept in one place. Storage is safe.\n\n"
    f"{ALPHA_2}A mapper moves rows. Storage stays apart.\n\n"
)
FIRST_SENTENCES = (
    "Commentary (pack: alpha)\n\n"
    f"{ALPHA_1}Storage is kept in one place.\n\n"
    f"{ALPHA_2}A mapper moves rows.\n\n"
)
ONE_BEST_SENTENCE = (
    "Commentary (pack: alpha)\n\n"
    f"{ALPHA_1}Storage is kept in one place.\n\n"
    f"{ALPHA_2}Storage stays apart.\n\n"
)
BETA = "Commentary (pack: beta)\n\n[1] notes.txt part 2\nStorage notes. More notes.\n\n"


# ---- the start and the end ----


def test_ctrl_d_ends_the_loop_and_writes_the_signals(type_at: Typed, workspace: Path) -> None:
    code, out, err = type_at(options=["--signals-out", "s.jsonl"])
    assert code == 0
    assert out == "alpha> ^D\n"
    assert err == opening()
    assert (workspace / "s.jsonl").read_text() == ""


@pytest.mark.parametrize("typed", [":q", ":quit", ":exit", ":q now", "  :q  "])
def test_a_quit_word_ends_the_loop_and_writes_the_signals(type_at: Typed, workspace: Path, typed: str) -> None:
    code, out, err = type_at(typed, "never read", options=["--signals-out", "s.jsonl"])
    assert code == 0
    assert out == f"alpha> {typed}\n"
    assert err == opening()
    assert (workspace / "s.jsonl").exists()


def test_a_blank_line_is_passed_over_and_ctrl_c_drops_the_line(type_at: Typed) -> None:
    code, out, err = type_at("", "   ", CTRL_C, ":q")
    assert code == 0
    assert out == "alpha> \nalpha>    \nalpha> ^C\nalpha> :q\n"
    assert err == opening()


def test_ctrl_c_during_a_question_keeps_the_loop(type_at: Typed) -> None:
    code, out, err = type_at("interrupt", ":q")
    assert code == 0
    assert out == "alpha> interrupt\n\nalpha> :q\n"
    assert err == opening()


def test_ctrl_c_while_the_pruner_loads_ends_the_run(type_at: Typed, monkeypatch: pytest.MonkeyPatch) -> None:
    def interrupted() -> None:
        raise KeyboardInterrupt

    replace_loader(monkeypatch, LOAD_PRUNER, interrupted)
    code, out, err = type_at(":compress 0.4", "never read")
    assert code == 130
    assert out == "alpha> :compress 0.4\n"
    assert err == opening()


# ---- the packs ----


@pytest.mark.parametrize("typed", [":packs", ":p", ":", ":packs beta"])
def test_the_packs_are_listed_with_the_active_one_marked(type_at: Typed, typed: str) -> None:
    code, out, err = type_at(typed)
    assert code == 0
    assert out == f"alpha> {typed}\n  *alpha  beta\nalpha> ^D\n"
    assert err == opening()


def test_a_packs_name_switches_to_it(type_at: Typed) -> None:
    code, out, err = type_at(":beta", "storage", ":packs", ":alpha", "storage")
    assert code == 0
    assert out == (
        "alpha> :beta\n"
        f"beta> storage\n{BETA}"
        "beta> :packs\n  alpha  *beta\n"
        "beta> :alpha\n"
        f"alpha> storage\n{WHOLE}"
        "alpha> ^D\n"
    )
    assert err == opening()


@pytest.mark.parametrize("word", ["gamma", "nothing", "Q"])
def test_an_unknown_word_says_which_packs_there_are(type_at: Typed, word: str) -> None:
    code, out, err = type_at(f":{word} more", ":packs")
    assert code == 0
    assert out == (
        f"alpha> :{word} more\n"
        f"  no command or built pack named '{word}'\n"
        "  to switch packs, type one of: :alpha  :beta\n"
        "alpha> :packs\n  *alpha  beta\n"
        "alpha> ^D\n"
    )
    assert err == opening()


# ---- the hints and the settings ----


@pytest.mark.parametrize("typed", [":help", ":h", ":?", ":help top"])
def test_help_goes_to_stdout(type_at: Typed, typed: str) -> None:
    code, out, err = type_at(typed)
    assert code == 0
    assert out == f"alpha> {typed}\n{hints()}alpha> ^D\n"
    assert err == opening()


def test_help_shows_the_settings_as_they_are_now(type_at: Typed) -> None:
    code, out, _ = type_at(":beta", ":top 3", ":sentences 2", ":compress 0.4", ":help")
    assert code == 0
    assert out == (
        "alpha> :beta\n"
        "beta> :top 3\n  3 passages per question\n"
        "beta> :sentences 2\n  each passage capped to 2 sentence(s)\n"
        "beta> :compress 0.4\n  sentences scoring below 0.4 are dropped\n"
        f"beta> :help\n{hints(packs='beta', top='3', sentences='2', compress='0.4')}"
        "beta> ^D\n"
    )


def test_top(type_at: Typed) -> None:
    code, out, err = type_at(":top 1", "storage", ":top 0", ":top x", ":top -1", ":top", "storage")
    one = f"Commentary (pack: alpha)\n\n{ALPHA_1}Storage is kept in one place. Storage is safe.\n\n"
    usage = "  usage: :top <k>\n"
    assert code == 0
    assert out == (
        "alpha> :top 1\n  1 passages per question\n"
        f"alpha> storage\n{one}"
        f"alpha> :top 0\n{usage}"
        f"alpha> :top x\n{usage}"
        f"alpha> :top -1\n{usage}"
        f"alpha> :top\n{usage}"
        f"alpha> storage\n{one}"
        "alpha> ^D\n"
    )
    assert err == opening()


@pytest.mark.parametrize("typed", [":open \u00b2", ":top \u00b2", ":sentences \u00b2"])
def test_a_digit_that_is_not_a_number_gets_the_usage(type_at: Typed, typed: str) -> None:
    code, out, _ = type_at("storage", typed, ":q")
    assert code == 0
    assert "  usage: " in out


@pytest.mark.parametrize("off", [":sentences off", ":sentences none", ":sentences 0", ":sentences"])
def test_sentences(type_at: Typed, off: str) -> None:
    code, out, err = type_at(":sentences 1", "storage", ":sentences x", "storage", off, "storage")
    assert code == 0
    assert out == (
        "alpha> :sentences 1\n  each passage capped to 1 sentence(s)\n"
        f"alpha> storage\n{ONE_BEST_SENTENCE}"
        "alpha> :sentences x\n  usage: :sentences <n>|off\n"
        f"alpha> storage\n{ONE_BEST_SENTENCE}"
        f"alpha> {off}\n  sentence cap off\n"
        f"alpha> storage\n{WHOLE}"
        "alpha> ^D\n"
    )
    assert err == opening()


@pytest.mark.parametrize("off", [":compress off", ":compress none", ":compress"])
def test_compress_loads_the_pruner_once(type_at: Typed, monkeypatch: pytest.MonkeyPatch, off: str) -> None:
    loaded = []

    def load() -> StubPruner:
        loaded.append(True)
        return StubPruner()

    replace_loader(monkeypatch, LOAD_PRUNER, load)
    code, out, err = type_at(":compress 0.4", "storage", ":compress high", "storage", off, "storage", ":compress 1")
    assert code == 0
    assert out == (
        "alpha> :compress 0.4\n  sentences scoring below 0.4 are dropped\n"
        f"alpha> storage\n{FIRST_SENTENCES}"
        "alpha> :compress high\n  usage: :compress <score>|off, score from 0 to 1\n"
        f"alpha> storage\n{FIRST_SENTENCES}"
        f"alpha> {off}\n  passages are shown whole\n"
        f"alpha> storage\n{WHOLE}"
        "alpha> :compress 1\n  sentences scoring below 1.0 are dropped\n"
        "alpha> ^D\n"
    )
    assert err == opening()
    assert loaded == [True]


def not_installed() -> None:
    raise ImportError("no spacy")


def test_compress_without_the_pruner(type_at: Typed, monkeypatch: pytest.MonkeyPatch) -> None:
    replace_loader(monkeypatch, LOAD_PRUNER, not_installed)
    code, out, err = type_at(":compress 0.4", "storage", ":help")
    assert code == 0
    assert out == (
        "alpha> :compress 0.4\n  :compress is not installed (no spacy); install 'sagerag[compress]'\n"
        f"alpha> storage\n{WHOLE}"
        f"alpha> :help\n{hints()}"
        "alpha> ^D\n"
    )
    assert err == opening()


# ---- pages ----


def test_open(type_at: Typed, workspace: Path) -> None:
    code, out, err = type_at(
        ":open 1", ":open", "storage", ":open 2", ":open 1 2", ":open 3", ":open 0", ":open x", ":open",
        options=["--signals-out", "s.jsonl"],
    )
    ask = "  ask a question first, then :open <n>\n"
    usage = "  usage: :open <n>, 1 to 2\n"
    assert code == 0
    assert out == (
        f"alpha> :open 1\n{ask}"
        f"alpha> :open\n{ask}"
        f"alpha> storage\n{WHOLE}"
        "alpha> :open 2\nPage three.\n"
        "alpha> :open 1 2\nPage one.\n"
        f"alpha> :open 3\n{usage}"
        f"alpha> :open 0\n{usage}"
        f"alpha> :open x\n{usage}"
        f"alpha> :open\n{usage}"
        "alpha> ^D\n"
    )
    assert err == opening()
    assert tags(workspace / "s.jsonl") == [
        "QUERY_RECEIVED", "QUERY_EMBEDDED", "DENSE_RANKED", "KEYWORD_RANKED", "RESULTS_FUSED",
        "CONTEXT_BLOCK_BUILT", "RETRIEVE_COMPLETE", "PAGE_OPENED", "PAGE_OPENED",
    ]


def test_next_and_back(type_at: Typed) -> None:
    code, out, err = type_at(
        ":next", ":back 2", "storage", ":next", ":open 1", ":back", ":next", ":next now", ":next", ":back"
    )
    closed = "  open a page first: :open <n>\n"
    assert code == 0
    assert out == (
        f"alpha> :next\n{closed}"
        f"alpha> :back 2\n{closed}"
        f"alpha> storage\n{WHOLE}"
        f"alpha> :next\n{closed}"
        "alpha> :open 1\nPage one.\n"
        "alpha> :back\n  that is the first page\n"
        "alpha> :next\nPage two.\n"
        "alpha> :next now\nPage three.\n"
        "alpha> :next\n  that is the last page\n"
        "alpha> :back\nPage two.\n"
        "alpha> ^D\n"
    )
    assert err == opening()


def test_passages_and_the_open_page_stay_with_their_pack_after_a_switch(type_at: Typed) -> None:
    code, out, err = type_at(
        ":beta", "storage", ":open 1", ":next", ":back", ":alpha", ":next", ":open 1", ":back"
    )
    assert code == 0
    assert out == (
        "alpha> :beta\n"
        f"beta> storage\n{BETA}"
        "beta> :open 1\nPart two.\n"
        "beta> :next\n  that is the last part\n"
        "beta> :back\nPart one.\n"
        "beta> :alpha\n"
        "alpha> :next\nPart two.\n"
        "alpha> :open 1\nPart two.\n"
        "alpha> :back\nPart one.\n"
        "alpha> ^D\n"
    )
    assert err == opening()


def test_a_page_that_will_not_open_leaves_the_one_that_was(
    type_at: Typed, monkeypatch: pytest.MonkeyPatch, workspace: Path
) -> None:
    real = store.open_page

    def only_page_one(directory: Path, document: str, number: int) -> Page:
        return real(directory, document if number == 1 else "no such file", number)

    monkeypatch.setattr(commands, "open_page", only_page_one)
    code, out, err = type_at(
        "storage", ":open 1", ":next", ":open 2", ":back", options=["--signals-out", "s.jsonl"]
    )
    refused = "error: 'no such file' is not a document in alpha. Documents: Book.pdf\n"
    assert code == 0
    assert out == (
        f"alpha> storage\n{WHOLE}"
        "alpha> :open 1\nPage one.\n"
        "alpha> :next\n"
        "alpha> :open 2\n"
        "alpha> :back\n  that is the first page\n"
        "alpha> ^D\n"
    )
    assert err == opening() + refused + refused
    assert tags(workspace / "s.jsonl")[-3:] == ["PAGE_OPENED", "PAGE_REFUSED", "PAGE_REFUSED"]


# ---- search loading ----


def test_the_prompt_appears_before_search_has_loaded(type_at: Typed, monkeypatch: pytest.MonkeyPatch) -> None:
    asked, waited = threading.Event(), []

    def slow_load() -> tuple[StubEmbedder, StubReranker, None]:
        waited.append(asked.wait(5))
        return StubEmbedder(), StubReranker(), None

    replace_loader(monkeypatch, LOAD_SEARCH, slow_load)
    code, out, err = type_at("storage", on_read=lambda line: asked.set())
    assert code == 0
    assert waited == [True]
    assert out == f"alpha> storage\n{WHOLE}alpha> ^D\n"
    assert err == opening()


def test_a_download_is_announced_before_the_prompt(type_at: Typed, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(display, "missing_parts", lambda *names: list(names))
    code, _, err = type_at(on_read=lambda line: print("PROMPT", file=sys.stderr))
    assert code == 0
    assert err == (
        "Downloading, once:\n"
        "  embedding model   Qwen3-Embedding-0.6B          1.2 GB\n"
        "  reranker          bge-reranker-v2-m3            2.3 GB\n"
        f"{opening()}PROMPT\n"
    )


def test_search_that_cannot_start_ends_with_1_and_writes_no_signals(
    type_at: Typed, monkeypatch: pytest.MonkeyPatch, workspace: Path
) -> None:
    replace_loader(monkeypatch, LOAD_SEARCH, lambda: (None, None, RuntimeError("no disk")))
    code, out, err = type_at("storage", "never read", options=["--signals-out", "s.jsonl"])
    assert code == 1
    assert out == "alpha> storage\n"
    assert err == opening() + "error: embedding model unavailable: no disk\n"
    assert not (workspace / "s.jsonl").exists()


def test_without_a_reranker_it_says_so_once(type_at: Typed, monkeypatch: pytest.MonkeyPatch) -> None:
    replace_loader(monkeypatch, LOAD_SEARCH, lambda: (StubEmbedder(), None, ImportError("no torch")))
    code, out, err = type_at("storage", "storage")
    assert code == 0
    assert out == f"alpha> storage\n{WHOLE}alpha> storage\n{WHOLE}alpha> ^D\n"
    assert err == opening() + "sagerag: reranker unavailable; results are not reranked (no torch)\n"


# ---- the options ----


def test_the_options_set_the_settings_the_loop_starts_with(type_at: Typed) -> None:
    options = ["beta", "--top", "3", "--sentences", "1", "--compress", "0.5"]
    code, out, err = type_at(":alpha", "storage", options=options)
    assert code == 0
    assert out == f"beta> :alpha\nalpha> storage\n{FIRST_SENTENCES}alpha> ^D\n"
    assert err == opening(packs="beta", top="3", sentences="1", compress="0.5")


def test_compress_asked_for_and_not_installed(type_at: Typed, monkeypatch: pytest.MonkeyPatch) -> None:
    replace_loader(monkeypatch, LOAD_PRUNER, not_installed)
    code, out, err = type_at("storage", options=["--compress", "0.5"])
    assert code == 0
    assert out == f"alpha> storage\n{WHOLE}alpha> ^D\n"
    assert err == (
        "sagerag: --compress is not installed (no spacy); install 'sagerag[compress]'\n" + opening()
    )


def test_a_template_of_ones_own_is_filled(type_at: Typed, workspace: Path) -> None:
    (workspace / "t.txt").write_text("<{{pack}}> {{passages}}", encoding="utf-8")
    code, out, _ = type_at("storage", options=["beta", "--template", "t.txt"])
    assert code == 0
    assert out == "beta> storage\n<beta> [1] notes.txt part 2\nStorage notes. More notes.\nbeta> ^D\n"


def test_a_template_without_the_marker_stops_the_start(type_at: Typed, workspace: Path) -> None:
    (workspace / "t.txt").write_text("none", encoding="utf-8")
    code, out, err = type_at(options=["--template", "t.txt"])
    assert (code, out, err) == (1, "", "error: template t.txt has no {{passages}} marker\n")


def test_a_pack_that_is_not_built_gives_way_to_the_first(type_at: Typed) -> None:
    code, out, err = type_at(options=["gamma"])
    assert code == 0
    assert out == "alpha> ^D\n"
    assert err == "pack not built: gamma; starting on alpha\n" + opening()


@pytest.mark.parametrize(
    "registry, says",
    [
        ({}, "error: no built packs\nAdd one: sagerag add ~/docs --name mydocs\n"),
        ({"gamma": {"dir": "g"}}, "error: no built packs\nBuild one: sagerag build\n"),
    ],
)
def test_without_a_built_pack_there_is_no_loop(
    type_at: Typed, workspace: Path, registry: dict[str, object], says: str
) -> None:
    (workspace / "registry.json").write_text(json.dumps(registry))
    assert type_at() == (1, "", says)


# ---- on a screen ----


def test_on_a_screen_passages_and_pages_are_drawn(type_at: Typed, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(display, "on_screen", lambda: True)
    note = "Long results open in a pager: space for the next page, q to come back.\n"
    code, out, err = type_at("storage", ":open 1")
    assert code == 0
    assert out == (
        "alpha> storage\n"
        "alpha  2 passages\n"
        "\n"
        " 1  Book.pdf\n"
        + "    p.1 · Patterns".ljust(80) + "\n"
        "\n"
        + "    Storage is kept in one place. Storage is safe.".ljust(80) + "\n"
        "\n"
        " 2  Book.pdf\n"
        + "    p.3 · Patterns > Mapper".ljust(80) + "\n"
        "\n"
        + "    A mapper moves rows. Storage stays apart.".ljust(80) + "\n"
        "\n"
        "alpha> :open 1\n"
        "Book.pdf\n"
        "p.1 of 3\n"
        "\n"
        + "Page one.".ljust(80) + "\n"
        "\n"
        "alpha> ^D\n"
    )
    assert err == f"SageRAG: search your own documents.\n\n{hints()}\n{note}\n"


def test_without_a_pager_the_hints_do_not_speak_of_one(type_at: Typed, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(display, "on_screen", lambda: True)
    code, out, err = type_at(options=["--no-pager"])
    assert (code, out, err) == (0, "alpha> ^D\n", opening())
