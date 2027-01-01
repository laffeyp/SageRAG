"""A question whose phrase is not in the book's own words, or is in the question, is a fault."""
import json
import runpy
from pathlib import Path

from sagerag.document import Passage, PassageKind
from sagerag.packs.store import IndexedSource, PackStore

CHECK = Path(__file__).resolve().parents[2] / "eval" / "check_questions.py"


def _pack(path: Path) -> None:
    passages = [
        Passage("Keep related words together. Use the active voice."),
        Passage("A diagram of two queues.", kind=PassageKind.FIGURE_CAPTION),
    ]
    source = IndexedSource("book.pdf", "book.pdf", "hash", [], passages, ["", ""], [[0.0], [0.0]], [])
    with PackStore.create(path, dim=1, recipe="") as store:
        store.save(source)


def _asked(question: str, phrase: str) -> dict:
    return {"question": question, "answer_doc": "book.pdf", "answer_phrase": phrase, "in_corpus": True}


def test_a_phrase_must_be_in_the_books_own_words_and_not_in_its_question(tmp_path):
    _pack(tmp_path / "packs" / "small" / "pack.db")
    questions = [
        _asked("How are words arranged?", "keep related words together"),
        _asked("What does the picture show?", "diagram of two queues"),
        _asked("What is said of passengers?", "ferries leave at noon"),
        _asked("Should I use the active voice?", "use the active voice"),
    ] + [{"question": "?", "answer_doc": None, "answer_phrase": None, "in_corpus": False}] * 5
    (tmp_path / "eval").mkdir()
    (tmp_path / "eval" / "questions-small.json").write_text(
        json.dumps({"pack": "small", "questions": questions}), encoding="utf-8"
    )

    found = runpy.run_path(str(CHECK))["faults"](tmp_path)

    tag = "questions-small.json#{} 'book.pdf' phrase={!r}: "
    missing = "phrase not found in any single passage of the book's own words in book.pdf"
    assert found == [
        tag.format(1, "diagram of two queues") + missing,
        tag.format(2, "ferries leave at noon") + missing,
        tag.format(3, "use the active voice") + "phrase appears in its own question (keyword echo)",
        "total in_corpus 4 is below the required 200",
    ]
